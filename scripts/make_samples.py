"""Create the invented sample invoices. Needs Microsoft Edge or Chrome to print to PDF."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "samples"

LABELS = {
    "he": ("חשבונית מס", "מספר חשבונית", "תאריך", "ח.פ.", "לכבוד", "תיאור", "סכום",
           "סכום לפני מע\"מ", "מע\"מ 18%", "סה\"כ לתשלום", "מסמך לדוגמה, נתונים מומצאים"),
    "ar": ("فاتورة ضريبية", "رقم الفاتورة", "التاريخ", "رقم المشغل", "إلى", "الوصف", "المبلغ",
           "المبلغ قبل الضريبة", "ضريبة القيمة المضافة 18%", "المبلغ الإجمالي", "مستند تجريبي، بيانات وهمية"),
    "en": ("Tax invoice", "Invoice number", "Date", "Tax ID", "Bill to", "Description", "Amount",
           "Subtotal", "VAT 18%", "Total due", "Sample document, invented data"),
}

INVOICES = [
    ("he-office-supplies", "he", "אור הדפסות בע\"מ", "000000018", "2026-1042", "03/12/2026", "סטודיו לדוגמה",
     [("נייר A4, עשר חבילות", "₪250.00"), ("טונר למדפסת", "₪750.00")], "₪1,000.00", "₪180.00", "₪1,180.00"),
    ("ar-catering", "ar", "مطبخ الزيتون", "000000026", "٣٠٧", "١٥/١٢/٢٠٢٦", "شركة المثال",
     [("وجبات غداء", "₪٢٬٠٠٠٫٠٠")], "₪٢٬٠٠٠٫٠٠", "₪٣٦٠٫٠٠", "₪٢٬٣٦٠٫٠٠"),
    ("en-hosting", "en", "Northwind Hosting Ltd", "000000034", "INV-7781", "18 December 2026", "Example Studio",
     [("Server hosting, monthly", "$400.00"), ("Backup storage", "$50.00")], "$450.00", "$81.00", "$531.00"),
    # The printed total is wrong on purpose: 600.00 + 108.00 is 708.00.
    ("he-wrong-total", "he", "מוסך הגלגל", "000000042", "5519", "10/12/2026", "סטודיו לדוגמה",
     [("טיפול תקופתי", "₪600.00")], "₪600.00", "₪108.00", "₪780.00"),
]


def page(inv: tuple) -> str:
    _, lang, supplier, tax_id, number, date, customer, items, subtotal, vat, total = inv
    t = LABELS[lang]
    rows = "".join(f"<tr><td>{d}</td><td class=n>{a}</td></tr>" for d, a in items)
    return f"""<!doctype html><html lang={lang} dir={"ltr" if lang == "en" else "rtl"}><meta charset=utf-8>
<style>@page{{size:A4;margin:22mm}}body{{font:15px Arial;color:#1c2733}}h1{{font-size:26px;margin:0}}
table{{width:100%;border-collapse:collapse;margin:26px 0}}td,th{{padding:9px 4px;border-bottom:1px solid #ccd5dc;text-align:start}}
.n{{text-align:end}}p{{margin:7px 0}}.t{{font-weight:bold;font-size:18px}}small{{color:#66727d}}</style>
<h1>{supplier}</h1><p>{t[3]}: {tax_id}</p><hr><h2>{t[0]}</h2>
<p>{t[1]}: {number}</p><p>{t[2]}: {date}</p><p>{t[4]}: {customer}</p>
<table><tr><th>{t[5]}</th><th class=n>{t[6]}</th></tr>{rows}</table>
<p>{t[7]}: {subtotal}</p><p>{t[8]}: {vat}</p><p class=t>{t[9]}: {total}</p><br><small>{t[10]}</small></html>"""


def browser() -> str:
    roots = [os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")]
    for root in roots:
        for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if root and (Path(root) / rel).is_file():
                return str(Path(root) / rel)
    for name in ("microsoft-edge", "google-chrome", "chromium"):
        if shutil.which(name):
            return name
    raise SystemExit("Install Edge or Chrome to create the samples.")


def main() -> None:
    import pypdfium2 as pdfium

    exe = browser()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for inv in INVOICES:
            html, pdf = Path(tmp) / f"{inv[0]}.html", OUT / f"{inv[0]}.pdf"
            html.write_text(page(inv), encoding="utf-8")
            subprocess.run([exe, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                            f"--user-data-dir={tmp}/profile", f"--print-to-pdf={pdf}", html.as_uri()],
                           check=True, capture_output=True, timeout=60)
            print("wrote", pdf.name)
    # A picture of the first invoice stands in for a scan: it has no text to check against.
    doc = pdfium.PdfDocument(OUT / "he-office-supplies.pdf")
    doc[0].render(scale=1.6).to_pil().convert("RGB").save(OUT / "he-scan.png")
    doc.close()
    print("wrote he-scan.png")


if __name__ == "__main__":
    main()
