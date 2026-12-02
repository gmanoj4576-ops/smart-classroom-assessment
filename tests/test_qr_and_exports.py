import io
import unittest

import cv2
import numpy as np
from openpyxl import load_workbook

from app.services.export_service import build_csv_bytes, build_pdf_summary_bytes, build_xlsx_bytes
from app.services.qr_service import generate_qr_png_bytes, generate_qr_svg


class TestQrAndExports(unittest.TestCase):
    def test_qr_png_decodes_accurately_with_opencv(self):
        payload = "http://127.0.0.1:8000/?join=EX-CS201A"
        png_bytes = generate_qr_png_bytes(payload, scale=8, border=4)
        arr = np.frombuffer(png_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        self.assertIsNotNone(img)
        detector = cv2.QRCodeDetector()
        decoded, _, _ = detector.detectAndDecode(img)
        self.assertEqual(decoded, payload)

    def test_qr_svg_output(self):
        svg = generate_qr_svg("http://127.0.0.1:8000/?join=EX-999999")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)

    def test_xlsx_csv_and_pdf_exports(self):
        headers = ["Roll", "Name", "Score"]
        rows = [["CS2026-001", "Aarav Mehta", "92.5%"]]

        csv_bytes = build_csv_bytes(headers, rows)
        self.assertIn(b"Aarav Mehta", csv_bytes)

        xlsx_bytes = build_xlsx_bytes("Sheet1", headers, rows)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb.active
        self.assertEqual(ws["A1"].value, "Roll")
        self.assertEqual(ws["B2"].value, "Aarav Mehta")

        pdf_bytes = build_pdf_summary_bytes("Exam Summary", "CS201", ["CS2026-001 | Aarav Mehta | 92.5%"])
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf_bytes)


if __name__ == "__main__":
    unittest.main()
