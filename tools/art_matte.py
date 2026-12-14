"""Single-object matte with light-paper keying or optional local ONNX segmentation."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


def _connected(mask, x, y):
    """Four-connected component containing (x, y)."""
    plane = Image.fromarray(mask.astype(np.uint8)).copy()
    ImageDraw.floodfill(plane, (int(x), int(y)), 2)
    return np.asarray(plane) == 2


def _remove_matte(pixels):
    rgb, alpha = pixels[:, :, :3], pixels[:, :, 3]
    rim = np.concatenate((pixels[0], pixels[-1], pixels[1:-1, 0], pixels[1:-1, -1]))
    if alpha.max() < 32:
        raise ValueError("empty or transparent image")
    if rim[:, 3].max() <= 4:
        # A real transparent PNG is already unassociated; do not unmatte it twice.
        return pixels.copy(), None, 0
    paper = rim[rim[:, 3] >= 128, :3]
    if len(paper) < len(rim) // 2:
        raise ValueError("unstable background opacity")
    bg = np.rint(np.median(paper, axis=0)).astype(np.int16)
    if bg.min() < 170 or bg.mean() < 205:
        raise ValueError("background is not light")
    deviation = np.abs(paper - bg).max(axis=1)
    noise = float(np.percentile(deviation, 99))
    if noise > 14:
        raise ValueError("unstable background or clipped subject")
    cutoff = max(10, int(np.ceil(noise)) + 5)
    if deviation.max() > cutoff + 6:
        raise ValueError("subject touches image edge or background is unstable")

    # On a flat antialiased boundary C = B + a*(F-B). The ratio of observed
    # contrast to the nearby solid colour's contrast estimates opacity.
    delta = rgb.astype(np.int16) - bg
    distance = np.abs(delta).max(axis=2).astype(np.uint8)
    peak = np.asarray(Image.fromarray(distance).filter(ImageFilter.MaxFilter(7)))
    strength = np.divide(distance, np.maximum(peak, 1), dtype=np.float32)
    # Only flood the outside paper; never use it to key internal highlights.
    weak = (distance <= cutoff) | (alpha <= 4)
    outside = _connected(np.pad(weak, 1, constant_values=True), 0, 0)[1:-1, 1:-1]
    if not ((distance >= max(32, cutoff * 2)) & (alpha >= 128)).any():
        raise ValueError("insufficient foreground contrast")
    # Restrict colour recovery to a three-pixel rim; otherwise a dark texture
    # next to a lighter one could punch transparency deep into the object.
    rim = Image.fromarray(outside.astype(np.uint8)).filter(ImageFilter.MaxFilter(7))
    edge = (np.asarray(rim) != 0) & ~outside & (distance > cutoff) & (strength < 0.97)
    out = pixels.copy()
    out[outside, 3] = 0
    a = strength[edge]
    out[edge, 3] = np.rint(alpha[edge] * a).astype(np.uint8)
    # Remove the paper contribution before any interpolation or compositing.
    out[edge, :3] = np.rint(bg + delta[edge] / a[:, None]).clip(0, 255).astype(np.uint8)
    return out, bg.tolist(), round(noise, 2)


def _isolate(pixels):
    mask = pixels[:, :, 3] > 5
    if not mask.any():
        raise ValueError("no foreground after matting")
    if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
        raise ValueError("clipped subject")
    # Seed in a dense region instead of picking up a stray dot in a corner.
    density = Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.BoxBlur(3))
    y, x = np.unravel_index(np.argmax(np.asarray(density) * mask), mask.shape)
    main = _connected(mask, x, y)
    count = int(main.sum())
    if count < max(16, mask.size * 0.0005):
        raise ValueError("subject too small")
    if mask.sum() - count > max(4, count * 0.01):
        raise ValueError("multiple objects or unstable background")
    pixels[~main] = 0
    image = Image.fromarray(pixels)
    return image.crop(image.getchannel("A").getbbox())


def segment(src, dst, model):
    """Produce a separate CPU matte candidate; never overwrite the raw source."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])
    with Image.open(src) as original:
        image = original.convert("RGB")
    rgb = np.asarray(image.resize((320, 320), Image.Resampling.LANCZOS), dtype=np.float32) / 255
    rgb = (rgb - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array(
        [0.229, 0.224, 0.225], dtype=np.float32
    )
    pred = session.run(None, {session.get_inputs()[0].name: rgb.transpose(2, 0, 1)[None]})[0][0, 0]
    if not np.isfinite(pred).all() or pred.max() < 0.75 or pred.min() > 0.15:
        raise ValueError("uncertain foreground segmentation")
    # Reject edge contacts before smoothing. Use the largest solid body to drop faint shadows.
    mapped = np.asarray(Image.fromarray(pred).resize(image.size, Image.Resampling.BICUBIC))
    hard = mapped > 0.55
    if np.any(hard[[0, -1], :]) or np.any(hard[:, [0, -1]]):
        raise ValueError("segmentation touches edge")
    if not 0.03 < hard.mean() < 0.78:
        raise ValueError("segmentation coverage invalid")
    alpha = np.clip((mapped - 0.32) / 0.46, 0, 1)
    image.putalpha(Image.fromarray(np.rint(255 * alpha).astype(np.uint8)))
    if Path(src).resolve() == Path(dst).resolve():
        raise ValueError("source overwrite")
    image.save(dst)


def process(src: Path, dst: Path, size: int = 128) -> dict:
    """Write only dst (RGBA PNG); return QC with exclusive right/bottom bounds.

    alpha_coverage is the fraction of output pixels with nonzero alpha. Reject
    ambiguous mattes before writing. Caller supplies an existing destination dir.
    """
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError("source and destination must differ")
    if type(size) is not int or not 16 <= size <= 4096:
        raise ValueError("size must be an integer from 16 to 4096")
    with Image.open(src) as im:
        if min(im.size) < 12 or im.width * im.height > 4096**2:
            raise ValueError("unsupported source dimensions")
        pixels = np.asarray(ImageOps.exif_transpose(im).convert("RGBA"))
    cutout, bg, noise = _remove_matte(pixels)
    subject = _isolate(cutout)
    margin = max(2, (size + 15) // 16)
    side = size - 2 * margin
    scale = side / max(subject.size)
    dims = tuple(round(d * scale) for d in subject.size)
    if min(dims) < 2:
        raise ValueError("subject too thin for target")
    # Premultiplied resampling keeps transparent RGB out of the visible edge.
    tile = subject.convert("RGBa").resize(dims, Image.Resampling.LANCZOS).convert("RGBA")
    canvas = Image.new("RGBA", (size, size))
    canvas.paste(tile, ((size - tile.width) // 2, (size - tile.height) // 2))
    data = np.array(canvas)
    alpha = data[:, :, 3]
    data[alpha <= 5] = 0
    output = Image.fromarray(data)
    bounds = output.getchannel("A").getbbox()
    coverage = float(np.count_nonzero(alpha) / alpha.size)
    if not bounds or coverage < 0.01 or alpha.max() < 128:
        raise ValueError("insufficient visible foreground")
    if min(bounds[0], bounds[1], size - bounds[2], size - bounds[3]) < margin:
        raise ValueError("insufficient padding")
    qc = {
        "size": size,
        "bounds": list(bounds),
        "alpha_coverage": coverage,
        "soft_edge_pixels": int(((alpha > 0) & (alpha < 255)).sum()),
        "background_rgb": bg,
        "border_noise_p99": noise,
    }
    output.save(dst, format="PNG")
    return qc
