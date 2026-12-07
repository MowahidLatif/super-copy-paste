"""Tk text box that mirrors its content to a file: a real X11 app to paste into."""
import sys
import tkinter as tk

out = sys.argv[1]
root = tk.Tk(className="ScpTarget")
root.title("scp target")
text = tk.Text(root, width=60, height=10)
text.pack()
text.focus_force()


def dump():
    with open(out, "w") as fh:
        fh.write(text.get("1.0", "end-1c"))
    root.after(100, dump)


root.after(300, lambda: (root.focus_force(), text.focus_set()))
dump()
root.mainloop()
