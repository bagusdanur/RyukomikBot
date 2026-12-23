import tempfile
import unittest

from raw_downloader.retry import download_images


class FakeResponse:
    status = 200

    def __init__(self, chunks):
        self.chunks = chunks

    async def read(self):
        return b"".join(self.chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class FakeSession:
    def get(self, url, **_kwargs):
        return FakeResponse([url[:8].encode(), url[8:].encode()])


class RawRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_download_keeps_numbered_page_order(self):
        with tempfile.TemporaryDirectory() as directory:
            complete = await download_images(
                FakeSession(),
                ["https://raw/first.webp", "https://raw/second.webp"],
                directory,
                source="test",
                extension_for=lambda _url: "webp",
            )
            self.assertTrue(complete)
            with open(f"{directory}/001.webp", "rb") as image:
                self.assertEqual(image.read(), b"https://raw/first.webp")
            with open(f"{directory}/002.webp", "rb") as image:
                self.assertEqual(image.read(), b"https://raw/second.webp")

    async def test_download_does_not_leave_partial_file(self):
        with tempfile.TemporaryDirectory() as directory:
            complete = await download_images(
                FakeSession(),
                ["https://raw/first.webp"],
                directory,
                source="test",
                extension_for=lambda _url: "webp",
            )
            self.assertTrue(complete)
            self.assertEqual(
                sorted(name for name in __import__("os").listdir(directory)),
                ["001.webp"],
            )
