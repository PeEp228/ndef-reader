import re
import time
from collections import deque

import numpy as np
import matplotlib
matplotlib.use('Agg')   # на Android без дисплея — только Agg
import matplotlib.pyplot as plt

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image as KivyImage
from kivy.uix.label import Label
from kivy.graphics.texture import Texture

from jnius import autoclass, PythonJavaClass, java_method

NfcAdapter = autoclass('android.nfc.NfcAdapter')
Ndef = autoclass('android.nfc.tech.Ndef')
PythonActivity = autoclass('org.kivy.android.PythonActivity')

POLL_INTERVAL = 0.4   # период опроса метки, сек
MAX_POINTS = 10       # окно графика по x


def to_bytes(java_array):
    """byte[] из pyjnius — список знаковых чисел, приводим к bytes."""
    return bytes(b & 0xFF for b in java_array)


def extract_text(message):
    """Достаёт текст из первой записи типа 'T' (text/plain)."""
    if message is None:
        return None
    records = message.getRecords()
    for i in range(len(records)):
        rec = records[i]
        if to_bytes(rec.getType()) == b'T':
            payload = to_bytes(rec.getPayload())
            lang_len = payload[0] & 0x3F          # статус: UTF-8 + длина 'en'
            return payload[1 + lang_len:].decode('utf-8', errors='replace')
    return None


def parse_values(text):
    """'REFER ADC0:823 MEAS ADC1:727' -> (823, 727)"""
    m_ref = re.search(r'REFER[^0-9]*(\d+)', text)
    m_meas = re.search(r'MEAS[^0-9]*(\d+)', text)
    return (int(m_ref.group(1)) if m_ref else None,
            int(m_meas.group(1)) if m_meas else None)


class ReaderCallback(PythonJavaClass):
    __javainterfaces__ = ['android/nfc/NfcAdapter$ReaderCallback']
    __javacontext__ = 'app'

    def __init__(self, app):
        super().__init__()
        self.app = app

    @java_method('(Landroid/nfc/Tag;)V')
    def onTagDiscovered(self, tag):
        self.app.poll_tag(tag)


class NdefApp(App):
    def build(self):
        self.adc_ref = deque(maxlen=MAX_POINTS)
        self.adc_meas = deque(maxlen=MAX_POINTS)

        self.fig = plt.figure(figsize=(4, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)

        root = BoxLayout(orientation='vertical', padding=10, spacing=8)
        self.img = KivyImage(allow_stretch=True, keep_ratio=True)
        self.status = Label(size_hint_y=None, height=30, color=(1, 1, 1, 1))
        root.add_widget(self.img)
        root.add_widget(self.status)

        Window.clearcolor = (0.08, 0.09, 0.12, 1)
        return root

    def set_status(self, text):
        """Обновление строки статуса (вызывать только из главного потока)."""
        self.status.text = text

    def on_start(self):
        Clock.schedule_once(lambda dt: self.draw_plot())   # пустой график
        self.start_reader()

    def on_stop(self):
        try:
            NfcAdapter.getDefaultAdapter(
                PythonActivity.mActivity).disableReaderMode(PythonActivity.mActivity)
        except Exception:
            pass

    def start_reader(self):
        activity = PythonActivity.mActivity
        adapter = NfcAdapter.getDefaultAdapter(activity)
        if adapter is None:
            self.set_status('NFC-адаптер не найден')
            return
        self.callback = ReaderCallback(self)
        flags = (NfcAdapter.FLAG_READER_NFC_A |
                 NfcAdapter.FLAG_READER_NFC_B |
                 NfcAdapter.FLAG_READER_NFC_F |
                 NfcAdapter.FLAG_READER_NFC_V)
        adapter.enableReaderMode(activity, self.callback, flags, None)
        self.set_status('Поднесите метку...')

    # ---- цикл опроса: выполняется в потоке NFC ----
    def poll_tag(self, tag):
        ndef = Ndef.get(tag)
        if ndef is None:
            Clock.schedule_once(lambda dt: self.set_status('Метка без NDEF'))
            return
        try:
            ndef.connect()
            Clock.schedule_once(lambda dt: self.set_status('Опрос метки...'))
            while True:
                msg = ndef.getNdefMessage()  # метку убрали — здесь вылетит исключение
                text = extract_text(msg)
                if text is not None:
                    ref, meas = parse_values(text)
                    # UI трогаем только из главного потока Kivy
                    Clock.schedule_once(lambda dt, t=text, r=ref, m=meas:
                                        self.on_new_values(t, r, m))
                time.sleep(POLL_INTERVAL)
        except Exception:
            Clock.schedule_once(
                lambda dt: self.set_status('Метка убрана. Поднесите снова'))

    def on_new_values(self, text, ref, meas):
        if ref is not None:
            self.adc_ref.append(ref)
        if meas is not None:
            self.adc_meas.append(meas)
        self.set_status(text)
        self.draw_plot()

    def draw_plot(self):
        self.ax.clear()
        x = range(1, len(self.adc_ref) + 1)
        self.ax.plot(x, self.adc_ref, 'o-', color='#4fa3ff', label='ADC0 (REFER)')
        self.ax.plot(x, self.adc_meas, 's--', color='#ff7f50', label='ADC1 (MEAS)')
        self.ax.set_xlim(1, MAX_POINTS)
        self.ax.set_title('Последние %d измерений' % MAX_POINTS, fontsize=9)
        self.ax.grid(True, alpha=0.3)
        self.ax.legend(fontsize=8, loc='best')
        self.fig.tight_layout()
        self.fig.canvas.draw()

        # буфер matplotlib -> текстура Kivy
        buf = np.asarray(self.fig.canvas.renderer.buffer_rgba())
        h, w = buf.shape[:2]
        if not hasattr(self, '_tex') or self._tex_size != (w, h):
            self._tex = Texture.create(size=(w, h))
            self._tex_size = (w, h)
        self._tex.blit_buffer(np.flipud(buf).copy(order='C').tobytes(),
                              colorfmt='rgba', bufferfmt='ubyte')
        self.img.texture = self._tex


if __name__ == '__main__':
    NdefApp().run()
