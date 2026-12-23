import os
import tempfile
import unittest

from PIL import Image

from raw_downloader.process_runner import merge_images_isolated, resize_images_isolated


class RawProcessRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_resize_runs_in_spawned_process(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "page.png")
            with Image.new("RGB", (20, 40), "white") as image:
                image.save(path)

            [result] = await resize_images_isolated([path], max_height=20)

            self.assertTrue(result.resized)
            with Image.open(path) as output:
                self.assertEqual(output.size, (10, 20))

    async def test_merge_runs_in_spawned_process(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for index, color in enumerate(("red", "blue"), 1):
                path = os.path.join(directory, f"{index:03d}.png")
                with Image.new("RGB", (20, 10), color) as image:
                    image.save(path)
                paths.append(path)

            outputs = await merge_images_isolated(
                paths, os.path.join(directory, "merged"), "chapter", max_height=20
            )

            self.assertEqual(len(outputs), 1)
            with Image.open(outputs[0]) as output:
                self.assertEqual(output.size, (20, 20))


if __name__ == "__main__":
    unittest.main()
