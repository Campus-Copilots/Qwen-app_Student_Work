import tempfile


def add_expense_item(amount, note, current_ledger, current_total):
    """记一笔账"""
    if amount is None or amount <= 0:
        return current_ledger, current_total, None
    note = note.strip() if note else "其他"
    record = f"• {note}: ¥{amount:.2f}"
    current_ledger = list(current_ledger or [])
    current_ledger.append(record)
    current_total = float(current_total or 0) + amount
    return current_ledger, current_total, record


def clear_expense_ledger():
    """清空账本"""
    return [], 0.0


def export_ledger_to_csv(current_ledger, current_total):
    """导出为 CSV 表格"""
    if not current_ledger:
        return None
    csv_content = "消费明细,金额\n"
    for item in current_ledger:
        parts = item.replace("• ", "").split(": ¥")
        if len(parts) == 2:
            csv_content += f"{parts[0]},{parts[1]}\n"
    csv_content += f"总计,{current_total:.2f}\n"

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".csv", mode="w", encoding="utf-8-sig")
    temp_file.write(csv_content)
    temp_file.close()
    return temp_file.name