import math
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from PIL import Image, ImageTk


@dataclass(frozen=True)
class PreviewGeometry:
    source_size: tuple[int, int]
    display_size: tuple[int, int]
    origin: tuple[int, int]

    def to_canvas(self, point):
        return tuple(
            start + (value + 0.5) * displayed / source
            for value, source, displayed, start in zip(point, self.source_size, self.display_size, self.origin)
        )

    def to_source(self, point):
        if any(not start <= value < start + displayed for value, displayed, start in
               zip(point, self.display_size, self.origin)):
            return None
        return tuple(
            max(0.0, min(source - 1, (value - start) * source / displayed - 0.5))
            for value, source, displayed, start in zip(point, self.source_size, self.display_size, self.origin)
        )


class PhotoPreview(ttk.Frame):
    def __init__(self, parent, title, on_point=None):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.image = None
        self.rendered = None
        self.geometry = None
        self.scale = None
        self.center = None
        self.points = ()
        self.confirmed = False
        self.pending_draw = None
        self.message = ""
        self.on_point = on_point

        tools = ttk.Frame(self)
        tools.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        if title:
            ttk.Label(tools, text=title, style="Section.TLabel").pack(anchor="w")
        zoom = ttk.Frame(tools)
        zoom.pack(anchor="w" if title else "e")
        for label, command in (
            ("−", lambda: self.change_zoom(1 / 1.5)), ("+", lambda: self.change_zoom(1.5)),
            ("Pas", lambda: self.set_zoom(None)), ("100%", lambda: self.set_zoom(1.0)),
        ):
            ttk.Button(zoom, text=label, command=command, style="Compact.TButton").pack(side="left", padx=(3, 0))

        self.canvas = tk.Canvas(self, width=1, height=1, background="#e9eef5", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        horizontal = ttk.Scrollbar(self, orient="horizontal", command=self.scroll_x)
        vertical = ttk.Scrollbar(self, orient="vertical", command=self.scroll_y)
        horizontal.grid(row=2, column=0, sticky="ew")
        vertical.grid(row=1, column=1, sticky="ns")
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<Button-1>", self.clicked)
        self.canvas.bind("<MouseWheel>", lambda event: self.wheel(event.delta > 0))
        self.canvas.bind("<Button-4>", lambda event: self.wheel(True))
        self.canvas.bind("<Button-5>", lambda event: self.wheel(False))
        for button in (2, 3):
            self.canvas.bind(f"<ButtonPress-{button}>", self.pan_start)
            self.canvas.bind(f"<B{button}-Motion>", self.pan_move)

    def set_image(self, image, message=""):
        self.image = image
        self.message = message
        self.rendered = None
        self.geometry = None
        self.scale = None
        self.center = None
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.queue_draw()

    def set_points(self, points, confirmed=False):
        self.points = tuple(points)
        self.confirmed = confirmed
        self.canvas.delete("points")
        self.draw_points()

    def scroll_x(self, *args):
        self.canvas.xview(*args)
        self.queue_draw()

    def scroll_y(self, *args):
        self.canvas.yview(*args)
        self.queue_draw()

    def pan_start(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.queue_draw()

    def wheel(self, zoom_in):
        self.change_zoom(1.25 if zoom_in else 1 / 1.25)
        return "break"

    def fit_scale(self):
        return min(1.0, self.canvas.winfo_width() / self.image.width, self.canvas.winfo_height() / self.image.height)

    def change_zoom(self, factor):
        if self.image is not None:
            fit = self.fit_scale()
            self.set_zoom(max(fit, min(8.0, (self.scale or fit) * factor)))

    def set_zoom(self, scale):
        if self.image is None:
            return
        if self.geometry is not None:
            canvas = self.canvas
            self.center = self.geometry.to_source((
                canvas.canvasx(canvas.winfo_width() / 2), canvas.canvasy(canvas.winfo_height() / 2),
            ))
        self.scale = scale
        self.queue_draw()

    def clicked(self, event):
        if self.geometry is not None and self.on_point is not None:
            point = self.geometry.to_source((self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)))
            if point is not None:
                self.on_point(point)

    def queue_draw(self, _event=None):
        if self.pending_draw is None:
            self.pending_draw = self.after_idle(self.draw)

    def draw(self):
        self.pending_draw = None
        canvas = self.canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if self.image is None:
            canvas.configure(scrollregion=(0, 0, width, height))
            canvas.create_text(width / 2, height / 2, text=self.message, fill="#324663",
                               justify="center", width=max(1, width - 32), font="TkDefaultFont")
            return
        scale = self.scale or self.fit_scale()
        dw, dh = (max(1, round(side * scale)) for side in self.image.size)
        x, y = max(0, (width - dw) // 2), max(0, (height - dh) // 2)
        self.geometry = PreviewGeometry(self.image.size, (dw, dh), (x, y))
        scroll_width, scroll_height = max(width, dw), max(height, dh)
        canvas.configure(scrollregion=(0, 0, scroll_width, scroll_height))
        if self.center is not None:
            cx, cy = self.geometry.to_canvas(self.center)
            canvas.xview_moveto((cx - width / 2) / scroll_width)
            canvas.yview_moveto((cy - height / 2) / scroll_height)
            self.center = None

        left = max(x, math.floor(canvas.canvasx(0)))
        top = max(y, math.floor(canvas.canvasy(0)))
        right = min(x + dw, math.ceil(canvas.canvasx(width)))
        bottom = min(y + dh, math.ceil(canvas.canvasy(height)))
        if left < right and top < bottom:
            sw, sh = self.image.size
            box = ((left - x) * sw / dw, (top - y) * sh / dh, (right - x) * sw / dw, (bottom - y) * sh / dh)
            cropped = self.image.resize((right - left, bottom - top), Image.Resampling.BILINEAR, box=box)
            self.rendered = ImageTk.PhotoImage(cropped, master=canvas)
            canvas.create_image(left, top, image=self.rendered, anchor="nw")
        self.draw_points()

    def draw_points(self):
        if self.geometry is None or not self.points:
            return
        canvas = self.canvas
        coords = [self.geometry.to_canvas(point) for point in self.points]
        color = "#166534" if self.confirmed else "#134fad"
        if len(coords) > 1:
            line = coords + coords[:1] if len(coords) == 4 else coords
            canvas.create_line(*line, width=5, fill="white", tags="points")
            canvas.create_line(*line, width=2, fill=color, tags="points")
        for index, (x, y) in enumerate(coords, start=1):
            canvas.create_oval(x - 10, y - 10, x + 10, y + 10, fill=color, outline="white", width=2, tags="points")
            canvas.create_text(x, y, text=str(index), fill="white", tags="points")
