def add_todo_item(task, current_state):
    """添加待办事项"""
    current_state = list(current_state or [])
    if task and task not in current_state:
        current_state.append(task.strip())
    return current_state

def complete_todo_item(checked_items, current_state):
    """勾选完成后，自动剔除该项"""
    current_state = list(current_state or [])
    if not checked_items:
        return current_state
    return [item for item in current_state if item not in checked_items]