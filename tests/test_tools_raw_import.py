import unittest
from io import BytesIO
from unittest.mock import patch
import zipfile

from PIL import Image

from dashboard.backend.routers import tools

class _Downloader:
    async def download_chapter(self, manga_id, chapter_id, save_dir):
        target = f"{save_dir}/fake/series-chapter-7"
        import os
        os.makedirs(target)
        Image.new("RGB", (20, 30), "white").save(f"{target}/001.png")
        Image.new("RGB", (20, 30), "black").save(f"{target}/002.webp")
        return target

class RawImportTests(unittest.IsolatedAsyncioTestCase):
    async def test_raw_zip_numbers_pages_in_order(self):
        with patch.object(tools, "get_downloader", return_value=_Downloader()):
            name, payload = await tools._raw_zip(
                {"source": "fake", "manga_id": "series", "chapter_id": "chapter-7"}
            )
        self.assertEqual(name, "fake-series-chapter-7.zip")
        with zipfile.ZipFile(BytesIO(payload)) as packed:
            self.assertEqual(sorted(packed.namelist()), ["001.png", "002.webp"])

if __name__ == "__main__":
    unittest.main()
