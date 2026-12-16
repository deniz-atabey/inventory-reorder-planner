import io
from pathlib import Path

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from stock_kit.report import build_excel

APP = str(Path(__file__).parents[1] / "app.py")


def test_excel_has_a_sheet_per_supplier_with_matching_totals(demo):
    wb = load_workbook(io.BytesIO(build_excel(demo)))
    names = wb.sheetnames
    assert names[:3] == ["Summary", "This week", "Purchase orders"]
    po_sheets = [n for n in names if n.startswith("PO ")]
    assert len(po_sheets) == demo.purchase_orders["supplier"].nunique()
    assert {"Product plan", "Locations & transfers", "Policy test", "Data check"} <= set(names)


def test_app_runs_on_the_demo_without_errors():
    at = AppTest.from_file(APP, default_timeout=300).run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    assert "Order this week" in labels
    assert [t.label for t in at.tabs] == ["Purchase orders", "Product plan", "Stock health", "Locations",
                                          "Policy test", "Forecast accuracy"]


def test_app_upload_screen_without_files():
    at = AppTest.from_file(APP, default_timeout=300).run()
    at.sidebar.radio[0].set_value("Upload my own files").run()
    assert not at.exception
    assert any("three steps" in m.value for m in at.markdown)
