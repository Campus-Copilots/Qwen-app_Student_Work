import csv
import io
import tempfile


def add_expense_item(amount, note, current_ledger, current_total):
    """记一笔账"""
    current_ledger = list(current_ledger or [])
    current_total = float(current_total or 0)
    if amount is None or amount <= 0:
        return current_ledger, current_total, None
    note = note.strip() if note else "其他"
    record = f"• {note}: ¥{amount:.2f}"
    current_ledger.append(record)
    current_total += amount
    return current_ledger, current_total, record


def clear_expense_ledger():
    """清空账本"""
    return [], 0.0


def export_ledger_to_csv(current_ledger, current_total):
    """导出为 CSV 表格（用 csv 模块写入，备注含逗号/引号也不会错列）"""
    if not current_ledger:
        return None
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["消费明细", "金额"])
    for item in current_ledger:
        # rsplit 从右边切，备注里即使有 ": ¥" 也不会劈错
        parts = item.replace("• ", "", 1).rsplit(": ¥", 1)
        if len(parts) == 2:
            writer.writerow([parts[0], parts[1]])
    writer.writerow(["总计", f"{current_total:.2f}"])

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".csv", mode="w", encoding="utf-8-sig", newline="")
    temp_file.write(buf.getvalue())
    temp_file.close()
    return temp_file.name
