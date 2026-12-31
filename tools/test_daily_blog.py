"""Offline unit checks for the Google-sheet automation helpers."""

import unittest
from datetime import date

from tools import daily_blog


class DailyBlogHelpersTest(unittest.TestCase):
    def test_sheet_dates_use_day_first_format(self):
        self.assertEqual(daily_blog.parse_date("15/10/2026"), date(2026, 10, 15))
        self.assertEqual(daily_blog.parse_date("2026-10-15"), date(2026, 10, 15))

    def test_real_sheet_headers_are_mapped(self):
        row = {
            "Blog date": "15/10/2026",
            "BLOG TITLE": "What Does an Interventional Radiologist Do?",
            "DR. NAME": "DR.TENSI",
            "Doc ID": "1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc",
            "Meta tile": "Approved title",
            "meta discripation": "Approved description",
            "_row_number": "16",
            "_sheet_id": "sheet-id",
            "_sheet_name": "OCT-2026",
            "_source_key": "sheet-id:OCT-2026:16",
        }
        item = daily_blog.sheet_item(row)
        self.assertEqual(item["scheduled_date"], "2026-10-15")
        self.assertEqual(item["author_label"], "DR.TENSI")
        self.assertEqual(item["doc_id"], "1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc")

    def test_blog_link_chips_and_thumbnail_status_are_mapped(self):
        row = {
            "Blog date": "01/01/2027",
            "BLOG TITLE": "Flat Feet vs Normal Foot Arches",
            "BLOG LINK": "https://docs.google.com/document/d/1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc/edit",
            "DR. NAME": "DR.TENSI",
            "thumbnail": "DONE",
            "_row_number": "2",
            "_sheet_id": "sheet-id",
            "_sheet_name": "JAN-2027",
            "_source_key": "sheet-id:JAN-2027:2",
        }
        item = daily_blog.sheet_item(row)
        self.assertEqual(item["doc_id"], "1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc")
        self.assertEqual(item["doc_ref"], row["BLOG LINK"])
        self.assertEqual(item["thumbnail_ref"], "")

    def test_drive_id_can_be_read_from_a_hyperlink_formula(self):
        self.assertEqual(
            daily_blog.extract_drive_file_id(
                '=HYPERLINK("https://drive.google.com/open?id=1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc","article")'
            ),
            "1H3uF0aL5MMy9zJDVvUq5hbORfDRTvsEXrJuhZOPqMGc",
        )

    def test_title_and_slug_are_stable(self):
        title = "What Does an Interventional Radiologist Do? Conditions Treated Without Major Surgery"
        self.assertEqual(
            daily_blog.slugify(title),
            "what-does-an-interventional-radiologist-do-conditions-treated-without-major-surgery",
        )


if __name__ == "__main__":
    unittest.main()
