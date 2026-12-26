"""Windows UI Automation for the explicitly selected Kiara rehearsal window."""
import base64
import ctypes
from ctypes import wintypes
from pathlib import Path

TITLE = "Kiara — fenêtre de recette"


class RehearsalWindow:
    def __init__(self, process, handle):
        self.process, self.handle = process, handle

    def target(self):
        import clr
        from System.Runtime.InteropServices import RuntimeEnvironment
        wpf = Path(str(RuntimeEnvironment.GetRuntimeDirectory())) / "WPF"
        for assembly in ("UIAutomationTypes", "UIAutomationClient"):
            clr.AddReference(str(wpf / (assembly + ".dll")))
        from System import IntPtr
        from System.Windows.Automation import AutomationElement, ControlType, TreeScope, PropertyCondition, ValuePattern
        root = AutomationElement.FromHandle(IntPtr(self.handle))
        if root.Current.ProcessId != self.process or root.Current.Name != TITLE:
            raise ValueError("La fenêtre de recette a changé. Rouvrez-la.")
        editor = root.FindFirst(TreeScope.Descendants, PropertyCondition(AutomationElement.AutomationIdProperty, "KiaraNote"))
        if (editor is None or editor.Current.ProcessId != self.process or editor.Current.IsPassword
                or editor.Current.ControlType != ControlType.Edit):
            raise ValueError("Le champ de la fenêtre de recette est indisponible.")
        return editor.GetCurrentPattern(ValuePattern.Pattern)

    def read(self):
        return str(self.target().Current.Value)

    def replace(self, before, after):
        editor = self.target()
        if str(editor.Current.Value) != before:
            raise ValueError("Le champ a changé depuis votre accord.")
        editor.SetValue(after)
        if self.read() != after:
            raise ValueError("La fenêtre n’a pas confirmé le texte.")
        return {"texte": after}

    def capture(self):
        self.target()
        import clr
        clr.AddReference("System.Drawing")
        from System.Drawing import Bitmap, Graphics
        from System.Drawing.Imaging import ImageFormat
        from System.IO import MemoryStream
        api = ctypes.WinDLL("user32", use_last_error=True)
        rect = wintypes.RECT()
        handle = wintypes.HWND(self.handle)
        if not api.GetWindowRect(handle, ctypes.byref(rect)):
            raise ValueError("La fenêtre ne peut pas être capturée.")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if not (0 < width <= 2560 and 0 < height <= 1440):
            raise ValueError("Réduisez la fenêtre de recette avant de la capturer.")
        bitmap = Bitmap(width, height)
        try:
            graphics = Graphics.FromImage(bitmap)
            try:
                dc = graphics.GetHdc()
                try:
                    if not api.PrintWindow(handle, wintypes.HDC(dc.ToInt64()), 2):
                        raise ValueError("La capture de la fenêtre a échoué.")
                finally:
                    graphics.ReleaseHdc(dc)
            finally:
                graphics.Dispose()
            stream = MemoryStream()
            try:
                bitmap.Save(stream, ImageFormat.Png)
                return {"type": "image", "mimeType": "image/png", "data": base64.b64encode(bytes(stream.ToArray())).decode()}
            finally:
                stream.Dispose()
        finally:
            bitmap.Dispose()
