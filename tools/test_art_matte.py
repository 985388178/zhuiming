"""Offline checks using only synthetic geometry. Run: python -B tools/test_art_matte.py"""

import json
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from art_matte import process

OUT = Path(__file__).resolve().parents[1] / "build" / "art-tests"


class MatteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory

        OUT.mkdir(exist_ok=True, parents=True)
        temp = TemporaryDirectory(dir=OUT)
        cls.addClassCleanup(temp.cleanup)
        cls.out = Path(temp.name)

    def paths(self, im):
        src, dst = self.out / "source.png", self.out / "candidate.png"
        im.save(src)
        return src, dst

    def accepted(self, im, size=128):
        src, dst = self.paths(im)
        original = src.read_bytes()
        qc = process(src, dst, size)
        self.assertEqual(original, src.read_bytes())
        self.assertEqual(qc, json.loads(json.dumps(qc, allow_nan=False)))
        with Image.open(dst) as image:
            self.assertEqual((image.format, image.mode, image.size), ("PNG", "RGBA", (size, size)))
            rgba = np.array(image)
            bounds = image.getchannel("A").getbbox()
        a = rgba[:, :, 3]
        self.assertEqual(qc["bounds"], list(bounds))
        self.assertAlmostEqual(qc["alpha_coverage"], np.mean(a > 0))
        self.assertFalse(rgba[a == 0].any())
        x, y, right, bottom = bounds
        self.assertTrue(min(x, y, size - right, size - bottom) > 0)
        self.assertLessEqual(abs(x + right - size), 1)
        self.assertLessEqual(abs(y + bottom - size), 1)
        return rgba, qc

    def rejected(self, im):
        src, dst = self.paths(im)
        original = src.read_bytes()
        dst.write_bytes(b"previous output")
        with self.assertRaises(ValueError):
            process(src, dst)
        self.assertEqual(dst.read_bytes(), b"previous output")
        self.assertEqual(src.read_bytes(), original)

    def test_offset_on_pale_paper(self):
        bg = (246, 239, 223)
        im = Image.new("RGB", (320, 160), bg)
        draw = ImageDraw.Draw(im)
        draw.rectangle((24, 16, 103, 55), fill=(20, 70, 160))
        draw.rectangle((44, 26, 83, 45), fill=bg)
        draw.point((302, 121), fill="black")
        data, qc = self.accepted(im)
        self.assertEqual(qc["background_rgb"], list(bg))
        self.assertEqual(qc["bounds"], [8, 36, 120, 92])
        self.assertEqual(data[64, 64].tolist(), [*bg, 255])

    def test_white_fringe_unmixed(self):
        # 112px wide: no resizing at 128, so the exact recovered edge is testable.
        im = Image.new("RGB", (150, 100), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((16, 12, 127, 71), fill=(195, 215, 235))
        draw.rectangle((17, 13, 126, 70), fill=(135, 175, 215))
        draw.rectangle((18, 14, 125, 69), fill=(15, 95, 175))
        data, qc = self.accepted(im)
        self.assertGreater(qc["soft_edge_pixels"], 100)
        np.testing.assert_allclose(data[64, 8], [15, 95, 175, 64], atol=4)
        np.testing.assert_allclose(data[64, 9], [15, 95, 175, 128], atol=3)

    def test_downscale_with_mild_paper_noise(self):
        pixels = np.random.default_rng(82).integers(248, 256, (300, 400, 3), dtype=np.uint8)
        im = Image.fromarray(pixels)
        ImageDraw.Draw(im).ellipse((55, 20, 294, 259), fill=(32, 48, 128))
        data, qc = self.accepted(im, 65)
        self.assertGreater(qc["soft_edge_pixels"], 0)
        edge = data[(data[:, :, 3] > 30) & (data[:, :, 3] < 220)]
        self.assertGreater(len(edge), 20)
        self.assertLess(int(edge[:, :3].max()), 150)

    def test_true_alpha_preserved(self):
        im = Image.new("RGBA", (180, 100), (255, 255, 255, 0))
        draw = ImageDraw.Draw(im)
        draw.rectangle((33, 20, 144, 79), fill=(40, 70, 100, 128))
        draw.rectangle((34, 21, 143, 78), fill=(40, 70, 100, 255))
        data, qc = self.accepted(im)
        self.assertIsNone(qc["background_rgb"])
        np.testing.assert_allclose(data[64, 8], [40, 70, 100, 128], atol=2)

    def test_unstable_background(self):
        im = Image.new("RGB", (128, 128), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((64, 0, 127, 127), fill=(190, 222, 245))
        draw.ellipse((32, 32, 95, 95), fill="black")
        self.rejected(im)

    def test_clipped_on_each_side(self):
        for x, y in [(0, 40), (87, 40), (40, 0), (40, 87)]:
            with self.subTest(x=x, y=y):
                im = Image.new("RGB", (128, 128), "white")
                ImageDraw.Draw(im).ellipse((x, y, x + 40, y + 40), fill="black")
                self.rejected(im)

    def test_empty_or_unsupported(self):
        for mode, color in [("RGB", "white"), ("RGB", "black"), ("RGBA", (17, 32, 40, 0))]:
            with self.subTest(color=color):
                self.rejected(Image.new(mode, (96, 96), color))

    def test_internal_color_boundary_stays_solid(self):
        im = Image.new("RGB", (150, 100), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((16, 12, 127, 71), fill=(60, 60, 60))
        draw.rectangle((72, 12, 127, 71), fill=(150, 150, 150))
        data, _ = self.accepted(im)
        self.assertTrue((data[54:74, 60:68, 3] == 255).all())

    def test_low_contrast_backdrop_only(self):
        im = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(im).ellipse((10, 10, 84, 84), fill=(237, 236, 239))
        self.rejected(im)

    def test_multiple_objects(self):
        im = Image.new("RGB", (128, 128), "white")
        for x in (20, 78):
            ImageDraw.Draw(im).rectangle((x, 30, x + 30, 80), fill="black")
        self.rejected(im)

    def segmented(self, prediction):
        from unittest import mock

        from art_matte import segment

        src, dst = self.paths(Image.new("RGB", (320, 320), "#1570ac"))
        runtime = mock.Mock()
        model = runtime.InferenceSession.return_value
        model.get_inputs.return_value = [mock.Mock()]
        model.get_inputs.return_value[0].name = "input"
        model.run.return_value = [prediction.astype(np.float32)[None, None]]
        with mock.patch.dict(sys.modules, {"onnxruntime": runtime}):
            segment(src, dst, "not-a-real-model.onnx")
        self.assertEqual(
            runtime.InferenceSession.call_args.kwargs["providers"], ["CPUExecutionProvider"]
        )
        self.assertEqual(model.run.call_args.args[1]["input"].shape, (1, 3, 320, 320))
        return dst

    def test_segmentation_alpha(self):
        pred = np.zeros((320, 320))
        pred[60:260, 60:260] = 1
        pred[59, 60:260] = 0.55
        with Image.open(self.segmented(pred)) as image:
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getpixel((160, 160))[3], 255)
            self.assertAlmostEqual(image.getpixel((160, 59))[3], 128, delta=1)

    def test_segmentation_uncertain(self):
        for score in (float("nan"), 0.5, 1.0, 0.0):
            with self.subTest(score=score), self.assertRaisesRegex(ValueError, "uncertain"):
                self.segmented(np.full((320, 320), score))

    def test_segmentation_touches_edge(self):
        pred = np.zeros((320, 320))
        pred[:140, 30:190] = 1
        with self.assertRaisesRegex(ValueError, "touches edge"):
            self.segmented(pred)

    def test_segmentation_coverage(self):
        for margin in (1, 150):
            pred = np.zeros((320, 320))
            pred[margin:-margin, margin:-margin] = 1
            with self.subTest(margin=margin), self.assertRaisesRegex(ValueError, "coverage"):
                self.segmented(pred)

    def test_never_overwrite_source(self):
        im = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(im).rectangle((12, 12, 75, 75), fill="black")
        src, _ = self.paths(im)
        original = src.read_bytes()
        with self.assertRaises(ValueError):
            process(src, src)
        self.assertEqual(src.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
