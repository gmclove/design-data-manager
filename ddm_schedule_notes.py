"""Schedule Notes window used by the Schedule Builder."""

import tkinter as tk
from tkinter import messagebox, ttk

from ddm_windows import grab, owned
from table_view import HeaderSort


class ScheduleNotesWindows:
    """Mixin for the Schedule Builder's ordered, history-backed schedule notes."""

    def _open_schedule_notes_window(self, parent, schedule, on_changed=None):
        window = tk.Toplevel(parent)
        window.title(f"Schedule Notes: {schedule.name}")
        owned(window, parent)
        grab(window)
        window.geometry("920x560")

        ttk.Label(
            window,
            text="Notes are numbered by position. Changes stay in the Schedule Builder until you Apply.",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(12, 8))
        if hasattr(self, "add_undo_controls"):
            undo_row = ttk.Frame(window)
            undo_row.pack(fill="x", padx=12, pady=(0, 6))
            self.add_undo_controls(window, undo_row, refresh=self._close_on_undo(window, "Schedule Notes")).pack(
                side="left")

        body = ttk.Frame(window, padding=(12, 0, 12, 8))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=4)
        body.rowconfigure(0, weight=1)

        notes_frame = ttk.LabelFrame(body, text="Schedule Notes", padding=8)
        notes_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        notes_frame.columnconfigure(0, weight=1)
        notes_frame.rowconfigure(0, weight=1)
        notes_tree = ttk.Treeview(
            notes_frame, columns=("position", "note", "status"), show="headings", selectmode="browse",
        )
        notes_tree.heading("position", text="#")
        notes_tree.heading("note", text="Note")
        notes_tree.heading("status", text="Status")
        notes_tree.column("position", width=42, stretch=False, anchor="center")
        notes_tree.column("note", width=300)
        notes_tree.column("status", width=72, stretch=False, anchor="center")
        notes_sorter = HeaderSort(notes_tree)
        notes_scroll = ttk.Scrollbar(notes_frame, orient="vertical", command=notes_tree.yview)
        notes_tree.configure(yscrollcommand=notes_scroll.set)
        notes_tree.grid(row=0, column=0, sticky="nsew")
        notes_scroll.grid(row=0, column=1, sticky="ns")

        history_frame = ttk.LabelFrame(body, text="Selected Note History", padding=8)
        history_frame.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        history_frame.columnconfigure(0, weight=1)
        history_frame.rowconfigure(0, weight=1)
        history_tree = ttk.Treeview(
            history_frame, columns=("when", "actor", "change"), show="headings", selectmode="browse",
        )
        history_tree.heading("when", text="When")
        history_tree.heading("actor", text="Who")
        history_tree.heading("change", text="Change")
        history_tree.column("when", width=145, stretch=False)
        history_tree.column("actor", width=110, stretch=False)
        history_tree.column("change", width=330)
        history_sorter = HeaderSort(history_tree)
        history_scroll = ttk.Scrollbar(history_frame, orient="vertical", command=history_tree.yview)
        history_tree.configure(yscrollcommand=history_scroll.set)
        history_tree.grid(row=0, column=0, sticky="nsew")
        history_scroll.grid(row=0, column=1, sticky="ns")

        actions = ttk.Frame(window, padding=(12, 0, 12, 8))
        actions.pack(fill="x")
        add_button = ttk.Button(actions, text="Add Note")
        edit_button = ttk.Button(actions, text="Edit Note")
        delete_button = ttk.Button(actions, text="Delete Note")
        up_button = ttk.Button(actions, text="Move Up")
        down_button = ttk.Button(actions, text="Move Down")
        for button in (add_button, edit_button, delete_button, up_button, down_button):
            button.pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="Done", style="Action.TButton", command=window.destroy).pack(side="right")

        def selected_comment():
            selection = notes_tree.selection()
            if not selection:
                return None
            return next((comment for comment in schedule.comments if comment["id"] == selection[0]), None)

        def history_summary(event):
            action = event.get("action", "changed")
            if action == "created":
                return f"Created at position {event.get('position', '?')}: {event.get('text', '')}"
            if action == "edited":
                return f"Edited: {event.get('old_text', '')} -> {event.get('new_text', '')}"
            if action == "moved":
                return f"Moved from #{event.get('old_position', '?')} to #{event.get('new_position', '?')}"
            if action == "deleted":
                return f"Deleted from position {event.get('position', '?')}: {event.get('text', '')}"
            return action.capitalize()

        def refresh(selected_id=None):
            for item in notes_tree.get_children():
                notes_tree.delete(item)
            for item in history_tree.get_children():
                history_tree.delete(item)

            active = schedule.active_comments()
            deleted = sorted(
                (comment for comment in schedule.comments if comment["deleted"]),
                key=lambda comment: comment.get("deleted_at") or comment["created_at"],
                reverse=True,
            )
            for comment in active + deleted:
                position = comment["position"] if not comment["deleted"] else "-"
                state = "Deleted" if comment["deleted"] else "Active"
                notes_tree.insert(
                    "", "end", iid=comment["id"], values=(position, comment["text"], state),
                )

            notes_sorter.refreshed()
            if selected_id and notes_tree.exists(selected_id):
                notes_tree.selection_set(selected_id)
                notes_tree.focus(selected_id)
            elif notes_tree.get_children():
                notes_tree.selection_set(notes_tree.get_children()[0])
            show_history()

        def show_history(_event=None):
            for item in history_tree.get_children():
                history_tree.delete(item)
            comment = selected_comment()
            if comment is not None:
                for index, event in enumerate(comment["history"]):
                    history_tree.insert(
                        "", "end", iid=f"{comment['id']}:{index}",
                        values=(event.get("timestamp", ""), event.get("actor", ""), history_summary(event)),
                    )
            history_sorter.refreshed()
            active = comment is not None and not comment["deleted"]
            state = "normal" if active else "disabled"
            for button in (edit_button, delete_button):
                button.configure(state=state)
            position = comment["position"] if active else None
            up_button.configure(state="normal" if position is not None and position > 1 else "disabled")
            down_button.configure(
                state="normal" if position is not None and position < len(schedule.active_comments()) else "disabled"
            )

        def changed(selected_id=None):
            refresh(selected_id)
            if on_changed is not None:
                on_changed()

        def prompt_text(title, initial=""):
            editor = tk.Toplevel(window)
            editor.title(title)
            owned(editor, window)
            grab(editor)
            editor.geometry("520x250")
            ttk.Label(editor, text="Note text", style="Section.TLabel").pack(
                anchor="w", padx=10, pady=(10, 4)
            )
            text_box = tk.Text(editor, height=6, wrap="word")
            text_box.pack(fill="both", expand=True, padx=10, pady=4)
            if initial:
                text_box.insert("1.0", initial)
            text_box.focus_set()
            result = {"text": None}

            def save():
                text = text_box.get("1.0", "end-1c").strip()
                if not text:
                    messagebox.showwarning("Schedule Note", "A note cannot be blank.", parent=editor)
                    return
                result["text"] = text
                editor.destroy()

            buttons = ttk.Frame(editor)
            buttons.pack(fill="x", padx=10, pady=(4, 10))
            ttk.Button(buttons, text="Cancel", command=editor.destroy).pack(side="right")
            ttk.Button(buttons, text="Save", style="Action.TButton", command=save).pack(
                side="right", padx=(0, 6)
            )
            editor.protocol("WM_DELETE_WINDOW", editor.destroy)
            window.wait_window(editor)
            if window.winfo_exists():
                grab(window)
            return result["text"]

        def add_note(text=None):
            if text is None:
                text = prompt_text("Add Schedule Note")
            if text is None:
                return
            comment = schedule.add_comment(text)
            changed(comment["id"])

        def edit_note(text=None):
            comment = selected_comment()
            if comment is None or comment["deleted"]:
                return
            if text is None:
                text = prompt_text("Edit Schedule Note", comment["text"])
            if text is None:
                return
            if schedule.edit_comment(comment["id"], text):
                changed(comment["id"])

        def delete_note():
            comment = selected_comment()
            if comment is None or comment["deleted"]:
                return
            if not messagebox.askyesno(
                "Delete Schedule Note",
                "Delete this note? It will be removed from Revit schedules, but its history will be retained.",
                parent=window,
            ):
                return
            schedule.delete_comment(comment["id"])
            changed()

        def move_note(offset):
            comment = selected_comment()
            if comment is None or comment["deleted"]:
                return
            schedule.move_comment(comment["id"], comment["position"] + offset)
            changed(comment["id"])

        notes_tree.bind("<<TreeviewSelect>>", show_history)
        add_button.configure(command=add_note)
        edit_button.configure(command=edit_note)
        delete_button.configure(command=delete_note)
        up_button.configure(command=lambda: move_note(-1))
        down_button.configure(command=lambda: move_note(1))
        refresh()

        window.notes_tree = notes_tree
        window.history_tree = history_tree
        window.add_note = add_note
        window.edit_note = edit_note
        window.delete_note = delete_note
        window.move_note = move_note
        window.refresh_notes = refresh
        return window
