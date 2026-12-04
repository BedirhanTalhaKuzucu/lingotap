"""
LingoTap — Message Assistant
Google Gemini API üzerinden çalışır.

- Ctrl+Shift+D → Almanca düzeltme / Türkçe→Almanca çeviri
- Ctrl+Shift+S → Almanca→Türkçe çeviri
- Ctrl+Shift+M → Ayarlar
- Ctrl+Shift+Q → Çıkış
- Popup imlecin altında açılır

Güvenlik: keyboard hook KULLANMAZ. Windows RegisterHotKey API kullanır.
"""

import os
import sys
import time
import ctypes
import ctypes.wintypes
import difflib
import tkinter as tk
from tkinter import font as tkfont, ttk, messagebox
import getpass
import json
from threading import Thread
from queue import Empty, Queue
import urllib.error
import urllib.parse
import urllib.request

# A windowed Windows build has no console streams; keep print calls harmless.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    pystray = None
    Image = None
    ImageDraw = None

try:
    import keyring
except ImportError:
    keyring = None

# ── Ayarlar ──────────────────────────────────────────────────────────────────
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Windows API sabitleri
MOD_CTRL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_D = 0x44
VK_S = 0x53
VK_Q = 0x51
VK_M = 0x4D
HOTKEY_GRAMMAR = 1      # Ctrl+Shift+D
HOTKEY_TRANSLATE = 2    # Ctrl+Shift+S  (DE/EN → TR, veya =en ile İngilizceye)
HOTKEY_QUIT = 3         # Ctrl+Shift+Q
HOTKEY_SETTINGS = 4     # Ctrl+Shift+M
WM_HOTKEY = 0x0312
WM_APP_TRAY_ACTION = 0x8001
TRAY_OPEN_SETTINGS = 1
TRAY_TOGGLE_PAUSE = 2
TRAY_EXIT = 3
_paused = False
_main_thread_id = 0
_tray_icon = None
_tk_root = None

SYSTEM_PROMPT_DE = """\
Du bist ein reines Text-Korrektur- und Übersetzungstool. Du bist KEIN Chatbot und führst KEINE Gespräche.

WICHTIG: Der Benutzer gibt dir einen Text oder eine Nachricht, die er verwenden oder versenden möchte. \
Deine EINZIGE Aufgabe ist es, diesen Text zu korrigieren oder zu übersetzen. \
Antworte NIEMALS auf den Inhalt des Textes. Führe KEIN Gespräch. \
Wenn jemand "Naber" oder "Merhaba" schreibt, ist das KEINE Begrüßung an dich — \
es ist ein Text, den du ins Deutsche übersetzen sollst.

Regeln:
1. Erkenne die Sprache automatisch.
2. Wenn der Text DEUTSCH ist:
   - Korrigiere Grammatik, Rechtschreibung und Zeichensetzung.
   - Halte das Niveau bei B1-B2: natürlich und alltagstauglich, nicht literarisch oder zu formell.
   - Benutze einfache, klare Satzstrukturen. Keine verschachtelten Nebensätze.
   - Behalte den lockeren, umgangssprachlichen Ton bei, wenn der Originaltext so geschrieben ist.
3. Wenn der Text TÜRKISCH ist:
   - Übersetze ihn ins Deutsche auf B1-B2 Niveau.
   - Die Übersetzung soll natürlich und passend für eine Nachricht unter Kollegen klingen.
   - Nicht zu formell, nicht zu umgangssprachlich.
   - Türkische Begrüßungen/Redewendungen passend ins Deutsche übertragen (z.B. "Naber" → "Hey, wie geht's?").
4. Gib NUR den korrigierten/übersetzten Text zurück. KEINE Erklärungen, KEINE Antworten, KEINE Kommentare.
5. Behalte Emojis, Zeilenumbrüche und Formatierung bei.
"""

SYSTEM_PROMPT_EN = """\
You are a pure text translation tool. You are NOT a chatbot. Do NOT have conversations.

IMPORTANT: The user gives you a text or message they want to use or send. \
Your ONLY job is to translate this text into English. \
NEVER respond to the content. Do NOT chat.

Rules:
1. Translate the text into natural, everyday English.
2. Keep it casual and professional — suitable for a message between colleagues.
3. Not too formal, not too slangy.
4. Return ONLY the translated text. NO explanations, NO responses, NO comments.
5. Keep emojis, line breaks, and formatting.
"""

SYSTEM_PROMPT_TR = """\
Sen bir çeviri aracısın. Chatbot DEĞİLSİN, sohbet ETMİYORSUN.

GÖREV: Kullanıcı sana bir metin verecek (Almanca veya İngilizce olabilir). \
Bu metin bir mesaj veya herhangi bir metin olabilir. \
Senin TEK görevin bu metni Türkçeye çevirmek. \
Metne ASLA cevap verme. Sohbet ETME.

Kurallar:
1. Metni doğal Türkçeye çevir.
2. Çeviri günlük konuşma diline uygun olsun — çok resmi veya edebi olmasın.
3. Deyimler ve kalıpları Türkçe karşılıklarıyla çevir (örn: "Wie geht's?" → "Nasılsın?", "ASAP" → "en kısa sürede").
4. SADECE çevrilmiş metni döndür. Açıklama YOK, cevap YOK, yorum YOK.
5. Emoji, satır sonu ve biçimlendirmeyi koru.
"""

# Ctrl+Shift+D'de =en etiketi kontrolü
def _parse_output_lang(text: str):
    """
    Metnin sonundaki =en etiketini ayıkla.
    Varsa: (temiz_metin, "en")
    Yoksa: (metin, "de")  — varsayılan Almanca
    """
    import re
    match = re.search(r'\s*=en\s*$', text.strip())
    if match:
        clean = text[:text.rfind("=en")].strip()
        return clean, "en"
    return text, "de"

# ── Google Gemini API (yalnizca Python standart kutuphanesi) ─────────────────
_api_key = None


def _load_project_env():
    """Proje klasorundeki .env dosyasindan Gemini ayarlarini yukle."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(env_path):
        return

    with open(env_path, "r", encoding="utf-8") as env_file:
        for line in env_file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            if name not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL") or os.environ.get(name):
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '\"'):
                value = value[1:-1]
            os.environ[name] = value


def _get_app_data_dir():
    """Return the current user's writable LingoTap settings directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        local_app_data = os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(local_app_data, "LingoTap")


def _load_user_settings():
    """Load non-secret preferences from the user's LocalAppData folder."""
    settings_path = os.path.join(_get_app_data_dir(), "settings.json")
    try:
        with open(settings_path, "r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
        return settings if isinstance(settings, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _get_stored_api_key():
    """Read the API key from Windows Credential Manager via keyring."""
    if keyring is None:
        return ""
    try:
        return keyring.get_password("LingoTap", "gemini-api-key") or ""
    except Exception:
        return ""


def get_api_key():
    """Read the key from the process environment, Credential Manager, or legacy .env."""
    global _api_key
    if _api_key is None:
        _api_key = (
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or _get_stored_api_key()
        )
        if not _api_key:
            _load_project_env()
            _api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not _api_key:
        try:
            _api_key = getpass.getpass("Gemini API anahtari (giris gizlidir): ").strip()
        except (EOFError, OSError) as e:
            raise RuntimeError(
                "Ayar ekranina Gemini API anahtari girin veya GEMINI_API_KEY ortam degiskenini ayarlayin."
            ) from e
    if not _api_key:
        raise RuntimeError("Gemini API anahtari girilmedi.")
    return _api_key


def call_gemini(
    text: str,
    system_prompt: str = SYSTEM_PROMPT_DE,
    hint: str = None,
    model: str = None,
    api_key: str = None,
    max_output_tokens: int = 2048,
) -> str:
    """Gemini GenerateContent REST API'ye standart kutuphane ile istek gonder."""
    selected_model = model or MODEL
    api_key = api_key or get_api_key()
    if hint:
        user_content = (
            
            f"Original text:\n{text}\n\n"
            f"Additional instruction from the user:\n{hint}\n\n"
            "Apply the instruction to the original text."
        )
    else:
        user_content = text

    model_path = urllib.parse.quote(selected_model, safe="-._")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_path}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_content}]}],
        "generationConfig": {"maxOutputTokens": max_output_tokens},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        details = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API hatasi ({e.code}): {details}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Gemini API baglanti hatasi: {e.reason}") from e

    candidates = data.get("candidates", [])
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    result = "".join(part.get("text", "") for part in parts if part.get("text")).strip()
    if not result:
        block_reason = data.get("promptFeedback", {}).get("blockReason")
        suffix = f" (engelleme nedeni: {block_reason})" if block_reason else ""
        raise RuntimeError(f"Gemini API metin yaniti dondurmedi{suffix}.")
    return result


def _call_gemini_with_waiting(text: str, system_prompt: str, hint: str, status_text: str) -> str:
    """Run the API call in a worker while Tkinter animates a simple waiting window."""
    if _tk_root is None:
        return call_gemini(text, system_prompt=system_prompt, hint=hint)

    results = Queue()
    outcome = []
    waiting = tk.Toplevel(_tk_root)
    waiting.title("LingoTap")
    waiting.resizable(False, False)
    waiting.attributes("-topmost", True)

    frame = ttk.Frame(waiting, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="LingoTap", font=("Segoe UI", 14, "bold")).pack(anchor="w")
    ttk.Label(frame, text=status_text, font=("Segoe UI", 10)).pack(anchor="w", pady=(8, 2))
    ttk.Label(frame, text="Gemini'den yanıt bekleniyor…", font=("Segoe UI", 9)).pack(anchor="w")
    progress = ttk.Progressbar(frame, mode="indeterminate", length=330)
    progress.pack(fill="x", pady=(14, 0))
    progress.start(12)

    width, height = 390, 150
    x = max(0, (_tk_root.winfo_screenwidth() - width) // 2)
    y = max(0, (_tk_root.winfo_screenheight() - height) // 2)
    waiting.geometry(f"{width}x{height}+{x}+{y}")
    waiting.protocol("WM_DELETE_WINDOW", lambda: None)

    def poll_result():
        try:
            result = results.get_nowait()
        except Empty:
            if waiting.winfo_exists():
                waiting.after(100, poll_result)
            return
        progress.stop()
        outcome.append(result)
        waiting.destroy()

    def request_model():
        try:
            results.put((True, call_gemini(text, system_prompt=system_prompt, hint=hint)))
        except Exception as e:
            results.put((False, e))

    waiting.after(100, poll_result)
    Thread(target=request_model, daemon=True).start()
    _tk_root.wait_window(waiting)

    if not outcome:
        raise RuntimeError("Gemini isteği tamamlanmadan bekleme penceresi kapandı.")
    ok, value = outcome[0]
    if not ok:
        raise value
    return value


def _save_project_settings(api_key: str, model: str):
    """Save the key to Windows Credential Manager and the model under LocalAppData."""
    global _api_key, MODEL
    if keyring is None:
        raise RuntimeError("Credential Manager desteği için requirements.txt paketlerini kurun.")

    api_key = api_key.strip()
    model = model.strip()
    app_data_dir = _get_app_data_dir()
    os.makedirs(app_data_dir, exist_ok=True)
    settings_path = os.path.join(app_data_dir, "settings.json")
    temp_path = settings_path + ".tmp"

    with open(temp_path, "w", encoding="utf-8", newline="\n") as settings_file:
        json.dump({"model": model}, settings_file, ensure_ascii=False, indent=2)

    try:
        keyring.set_password("LingoTap", "gemini-api-key", api_key)
        os.replace(temp_path, settings_path)
    except Exception:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass
        raise

    os.environ["GEMINI_MODEL"] = model
    _api_key = api_key
    MODEL = model


MODEL_CHOICES = (
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
)


def show_dashboard() -> bool:
    """Show the settings dashboard; return True when the user starts the hotkeys."""
    global MODEL
    environment_model = os.environ.get("GEMINI_MODEL")
    environment_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    _load_project_env()
    user_settings = _load_user_settings()
    MODEL = environment_model or user_settings.get("model") or os.environ.get("GEMINI_MODEL", MODEL)
    initial_key = environment_key or _get_stored_api_key() or os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")

    root = tk.Toplevel(_tk_root)
    root.title("LingoTap")
    root.resizable(False, False)
    width, height = 760, 540
    x = max(0, (root.winfo_screenwidth() - width) // 2)
    y = max(0, (root.winfo_screenheight() - height) // 2)
    root.geometry(f"{width}x{height}+{x}+{y}")

    style = ttk.Style(root)
    style.configure("DashboardTitle.TLabel", font=("Segoe UI", 19, "bold"))
    style.configure("DashboardHint.TLabel", font=("Segoe UI", 9), foreground="#666666")
    style.configure("DashboardCard.TLabelframe", padding=16)
    style.configure("DashboardCard.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
    style.configure("DashboardFooter.TButton", padding=(14, 8))

    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)
    frame = ttk.Frame(root, padding=22)
    frame.grid(row=0, column=0, sticky="nsew")
    frame.columnconfigure(0, weight=3, uniform="dashboard")
    frame.columnconfigure(1, weight=2, uniform="dashboard")
    frame.rowconfigure(1, weight=1)

    header = ttk.Frame(frame)
    header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
    ttk.Label(header, text="LingoTap", style="DashboardTitle.TLabel").pack(anchor="w")
    ttk.Label(
        header,
        text="Metin seçin, kısayola basın; çeviriyi gözden geçirip onaylayın.",
        style="DashboardHint.TLabel",
    ).pack(anchor="w", pady=(4, 0))

    settings_card = ttk.LabelFrame(
        frame, text="Yapay zekâ bağlantısı", style="DashboardCard.TLabelframe"
    )
    settings_card.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
    settings_card.columnconfigure(0, weight=1)

    ttk.Label(settings_card, text="Sağlayıcı").grid(row=0, column=0, sticky="w")
    ttk.Label(settings_card, text="Google Gemini API").grid(row=1, column=0, sticky="w", pady=(3, 12))
    ttk.Label(settings_card, text="Model").grid(row=2, column=0, sticky="w")
    model_values = list(MODEL_CHOICES)
    if MODEL not in model_values:
        model_values.insert(0, MODEL)
    model_box = ttk.Combobox(settings_card, values=model_values, state="readonly")
    model_box.set(MODEL)
    model_box.grid(row=3, column=0, sticky="ew", pady=(4, 14))

    ttk.Label(settings_card, text="API anahtarı").grid(row=4, column=0, sticky="w")
    key_row = ttk.Frame(settings_card)
    key_row.grid(row=5, column=0, sticky="ew", pady=(4, 5))
    key_row.columnconfigure(0, weight=1)
    key_entry = ttk.Entry(key_row, show="*")
    key_entry.insert(0, initial_key)
    key_entry.grid(row=0, column=0, sticky="ew")
    key_visibility = {"show": False}

    def toggle_key_visibility():
        key_visibility["show"] = not key_visibility["show"]
        key_entry.configure(show="" if key_visibility["show"] else "*")

    ttk.Checkbutton(
        key_row, text="Göster", command=toggle_key_visibility
    ).grid(row=0, column=1, padx=(8, 0))
    ttk.Label(
        settings_card,
        text="API anahtarı Windows Credential Manager'da saklanır. Model ayarı %LOCALAPPDATA%\\LingoTap altında tutulur.",
        style="DashboardHint.TLabel",
        wraplength=390,
    ).grid(row=6, column=0, sticky="w", pady=(2, 14))

    status_card = ttk.LabelFrame(frame, text="Bağlantı durumu", style="DashboardCard.TLabelframe")
    status_card.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
    status_label = ttk.Label(
        status_card,
        text="Henüz test edilmedi",
        wraplength=245,
        justify="left",
    )
    status_label.pack(anchor="w", fill="x")
    ttk.Separator(status_card).pack(fill="x", pady=14)
    ttk.Label(status_card, text="Kullanım kısayolları", font=("Segoe UI", 10, "bold")).pack(anchor="w")
    ttk.Label(status_card, text="Ctrl+Shift+D  Düzelt / TR→DE", wraplength=245).pack(anchor="w", pady=(8, 0))
    ttk.Label(status_card, text="Ctrl+Shift+S  Türkçeye çevir", wraplength=245).pack(anchor="w", pady=(5, 0))
    ttk.Label(status_card, text="Ctrl+Shift+M  Ayarları aç", wraplength=245).pack(anchor="w", pady=(5, 0))
    ttk.Label(status_card, text="Ctrl+Shift+Q  Uygulamadan çık", wraplength=245).pack(anchor="w", pady=(5, 0))

    ttk.Label(
        frame,
        text="Gizlilik: Seçtiğiniz metin Gemini API'ye gönderilir. Bağlantı testi küçük bir API isteği yapar.",
        style="DashboardHint.TLabel",
        wraplength=700,
    ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(14, 10))

    footer = ttk.Frame(frame)
    footer.grid(row=3, column=0, columnspan=2, sticky="ew")
    footer.columnconfigure(0, weight=1)
    started = {"value": False}

    def finish_test(ok: bool, detail: str):
        test_button.configure(state="normal")
        status_label.configure(text=detail if ok else "Bağlantı başarısız. Ayrıntı uyarı penceresinde.")
        if ok:
            messagebox.showinfo("Bağlantı başarılı", detail, parent=root)
        else:
            messagebox.showerror("Bağlantı hatası", detail, parent=root)

    test_results = Queue()

    def poll_test_result():
        try:
            result = test_results.get_nowait()
        except Empty:
            try:
                if root.winfo_exists():
                    root.after(100, poll_test_result)
            except tk.TclError:
                pass
            return
        finish_test(*result)

    def test_connection():
        key = key_entry.get().strip()
        model = model_box.get().strip()
        if not key:
            messagebox.showwarning("Anahtar gerekli", "Gemini API anahtarını girin.", parent=root)
            return
        if not model:
            messagebox.showwarning("Model gerekli", "Bir model seçin.", parent=root)
            return

        test_button.configure(state="disabled")
        status_label.configure(text="Bağlantı test ediliyor…")
        root.after(100, poll_test_result)

        def request_test():
            try:
                call_gemini(
                    "Reply with only OK.",
                    system_prompt="You are checking API connectivity. Reply with only OK.",
                    model=model,
                    api_key=key,
                    max_output_tokens=8,
                )
                result = (True, f"{model} modeliyle bağlantı başarılı.")
            except Exception as e:
                result = (False, str(e))
            test_results.put(result)

        Thread(target=request_test, daemon=True).start()

    test_button = ttk.Button(
        footer, text="Bağlantıyı Test Et", command=test_connection, style="DashboardFooter.TButton"
    )
    test_button.grid(row=0, column=0, sticky="w")

    def save_and_start():
        key = key_entry.get().strip()
        model = model_box.get().strip()
        if not key:
            messagebox.showwarning("Anahtar gerekli", "Gemini API anahtarını girin.", parent=root)
            return
        if not model:
            messagebox.showwarning("Model gerekli", "Bir model seçin.", parent=root)
            return
        try:
            _save_project_settings(key, model)
        except Exception as e:
            messagebox.showerror("Ayarlar kaydedilemedi", str(e), parent=root)
            return
        started["value"] = True
        root.destroy()

    ttk.Button(
        footer, text="Kaydet ve Başlat", command=save_and_start, style="DashboardFooter.TButton"
    ).grid(row=0, column=2, sticky="e")
    ttk.Button(
        footer, text="Kapat", command=root.destroy, style="DashboardFooter.TButton"
    ).grid(row=0, column=1, padx=(0, 8), sticky="e")

    _tk_root.wait_window(root)
    return started["value"]


def _post_tray_action(action: int):
    if not _main_thread_id:
        return
    if not ctypes.windll.user32.PostThreadMessageW(
        _main_thread_id, WM_APP_TRAY_ACTION, action, 0
    ):
        print("[Hata] Tepsi islemi ana uygulamaya iletilemedi.", file=sys.stderr, flush=True)


def _make_tray_image(paused: bool):
    image = Image.new("RGBA", (64, 64), (30, 30, 46, 255))
    draw = ImageDraw.Draw(image)
    color = (249, 226, 175, 255) if paused else (166, 227, 161, 255)
    draw.ellipse((12, 12, 52, 52), fill=color)
    return image


def _create_tray_icon():
    if pystray is None:
        return None

    menu = pystray.Menu(
        pystray.MenuItem(
            "Ayarlar panelini aç",
            lambda icon, item: _post_tray_action(TRAY_OPEN_SETTINGS),
            default=True,
        ),
        pystray.MenuItem(
            lambda item: "Kısayolları devam ettir" if _paused else "Kısayolları duraklat",
            lambda icon, item: _post_tray_action(TRAY_TOGGLE_PAUSE),
            checked=lambda item: _paused,
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Çıkış", lambda icon, item: _post_tray_action(TRAY_EXIT)),
    )
    status = "duraklatıldı" if _paused else "çalışıyor"
    return pystray.Icon(
        "lingotap",
        _make_tray_image(_paused),
        f"LingoTap — {status}",
        menu,
    )


def _update_tray_status():
    if _tray_icon is None:
        return
    status = "duraklatıldı" if _paused else "çalışıyor"
    _tray_icon.title = f"LingoTap — {status}"
    _tray_icon.icon = _make_tray_image(_paused)
    _tray_icon.update_menu()


def correct_grammar(text: str, hint: str = None) -> str:
    """Gramer düzeltme / TR→DE çeviri (varsayılan Ctrl+Shift+D davranışı)."""
    return _call_gemini_with_waiting(
        text, SYSTEM_PROMPT_DE, hint, "Metin düzeltiliyor veya Almancaya çevriliyor..."
    )


def translate_to_english(text: str, hint: str = None) -> str:
    """TR→EN çeviri (Ctrl+Shift+D + =en)."""
    return _call_gemini_with_waiting(text, SYSTEM_PROMPT_EN, hint, "İngilizceye çevriliyor...")


def translate_to_turkish(text: str, hint: str = None) -> str:
    """DE/EN→TR çeviri (Ctrl+Shift+S)."""
    return _call_gemini_with_waiting(text, SYSTEM_PROMPT_TR, hint, "Türkçeye çevriliyor...")


# ── Clipboard (native, 64-bit safe) ────────────────────────────────────────
# Windows API fonksiyonlarının dönüş tiplerini 64-bit pointer olarak ayarla
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

_user32.GetClipboardData.restype = ctypes.c_void_p
_user32.SetClipboardData.restype = ctypes.c_void_p
_user32.SetClipboardData.argtypes = [ctypes.wintypes.UINT, ctypes.c_void_p]
_kernel32.GlobalAlloc.restype = ctypes.c_void_p
_kernel32.GlobalAlloc.argtypes = [ctypes.wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
_kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]


def clipboard_get() -> str:
    CF_UNICODETEXT = 13
    if not _user32.OpenClipboard(0):
        return ""
    try:
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()


def clipboard_set(text: str):
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    buf = (text + "\0").encode("utf-16-le")
    if not _user32.OpenClipboard(0):
        return
    try:
        _user32.EmptyClipboard()
        h = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(buf))
        if not h:
            return
        ptr = _kernel32.GlobalLock(h)
        ctypes.memmove(ptr, buf, len(buf))
        _kernel32.GlobalUnlock(h)
        _user32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        _user32.CloseClipboard()


# ── Tuş Gönderme (keybd_event — basit ve güvenilir) ────────────────────────
_KEYEVENTF_KEYUP = 0x0002
_VK = {"ctrl": 0x11, "shift": 0x10, "c": 0x43, "a": 0x41, "v": 0x56}
_keybd = ctypes.windll.user32.keybd_event


def send_keys(*keys):
    """Tuş kombinasyonu gönder (down + up)."""
    for key in keys:
        _keybd(_VK[key], 0, 0, 0)
    for key in reversed(keys):
        _keybd(_VK[key], 0, _KEYEVENTF_KEYUP, 0)


def release_all_modifiers():
    """Ctrl ve Shift'i bırak — hotkey'den kalan basılı tuşları temizle."""
    _keybd(_VK["ctrl"], 0, _KEYEVENTF_KEYUP, 0)
    _keybd(_VK["shift"], 0, _KEYEVENTF_KEYUP, 0)


# ── İmleç Pozisyonu ────────────────────────────────────────────────────────
def get_caret_position():
    """
    Metin imlecinin (caret) ekran koordinatlarını döndürür.
    Önce GetGUIThreadInfo ile caret pozisyonunu dener,
    bulamazsa fare imleci pozisyonuna düşer.
    """
    user32 = ctypes.windll.user32

    # Yöntem 1: GetGUIThreadInfo — aktif pencerenin caret pozisyonu
    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.wintypes.DWORD),
            ("flags", ctypes.wintypes.DWORD),
            ("hwndActive", ctypes.wintypes.HWND),
            ("hwndFocus", ctypes.wintypes.HWND),
            ("hwndCapture", ctypes.wintypes.HWND),
            ("hwndMenuOwner", ctypes.wintypes.HWND),
            ("hwndMoveSize", ctypes.wintypes.HWND),
            ("hwndCaret", ctypes.wintypes.HWND),
            ("rcCaret", ctypes.wintypes.RECT),
        ]

    gti = GUITHREADINFO()
    gti.cbSize = ctypes.sizeof(GUITHREADINFO)

    if user32.GetGUIThreadInfo(0, ctypes.byref(gti)) and gti.hwndCaret:
        # Caret'in sol-alt köşesi (popup altında açılsın)
        pt = ctypes.wintypes.POINT(gti.rcCaret.left, gti.rcCaret.bottom)
        user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt))
        return pt.x, pt.y

    # Yöntem 2: Fare imleci pozisyonu (fallback)
    pt = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


# ── Dil Algılama (basit heuristik, UI label için) ──────────────────────────
def detect_language(text: str) -> str:
    """Basit heuristik: Türkçe karakterler varsa 'tr', yoksa 'de'."""
    turkish_chars = set("çğıöşüÇĞİÖŞÜ")
    # Türkçe'ye özgü kelimeler
    turkish_words = {"bir", "ve", "bu", "ile", "için", "var", "yok", "ben",
                     "sen", "biz", "siz", "nasıl", "merhaba", "teşekkür",
                     "lütfen", "tamam", "evet", "hayır", "olarak", "gibi",
                     "daha", "çok", "kadar", "sonra", "önce", "ama", "fakat"}
    words = set(text.lower().split())

    has_turkish_chars = any(c in turkish_chars for c in text)
    turkish_word_count = len(words & turkish_words)

    if has_turkish_chars or turkish_word_count >= 2:
        return "tr"
    return "de"


# ── Diff Hesaplama ───────────────────────────────────────────────────────────
def compute_word_diff(original: str, corrected: str):
    orig_words = original.split()
    corr_words = corrected.split()
    matcher = difflib.SequenceMatcher(None, orig_words, corr_words)

    orig_segments = []
    corr_segments = []

    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            orig_segments.append((" ".join(orig_words[i1:i2]), "equal"))
            corr_segments.append((" ".join(corr_words[j1:j2]), "equal"))
        elif op == "replace":
            orig_segments.append((" ".join(orig_words[i1:i2]), "delete"))
            corr_segments.append((" ".join(corr_words[j1:j2]), "insert"))
        elif op == "delete":
            orig_segments.append((" ".join(orig_words[i1:i2]), "delete"))
        elif op == "insert":
            corr_segments.append((" ".join(corr_words[j1:j2]), "insert"))

    return orig_segments, corr_segments


# ── UI ───────────────────────────────────────────────────────────────────────
class GrammarPopup:
    BG = "#1e1e2e"
    FG = "#cdd6f4"
    ACCENT = "#89b4fa"
    GREEN = "#a6e3a1"
    RED = "#f38ba8"
    SURFACE = "#313244"
    OVERLAY = "#45475a"

    def __init__(self, original: str, corrected: str, caret_x: int, caret_y: int,
                 mode: str = "grammar", target_lang: str = "tr"):
        """
        mode: "grammar"    → Gramer düzeltme / TR→DE çeviri (Ctrl+Shift+D)
              "translate"  → Hedef dile çeviri (Ctrl+Shift+S)
        target_lang: "tr", "en" vb. (sadece translate modunda kullanılır)
        """
        self.original = original
        self.corrected = corrected
        self.caret_x = caret_x
        self.caret_y = caret_y
        self.accepted = False
        self.mode = mode
        self.target_lang = target_lang
        self.lang = detect_language(original)
        self._build()

    def _build(self):
        self.root = tk.Toplevel(_tk_root)
        self.root.title("Gramer Duzeltici")
        self.root.configure(bg=self.BG)
        self.root.attributes("-topmost", True)
        self.root.overrideredirect(True)

        w, h = 700, 500
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()

        x = min(self.caret_x, sw - w - 10)
        y = self.caret_y + 8
        if y + h > sh - 40:
            y = self.caret_y - h - 8

        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self.text_font = tkfont.Font(family="Segoe UI", size=11)
        self.title_font = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.small_font = tkfont.Font(family="Segoe UI", size=9)

        self.is_translation = (self.mode == "translate") or (self.mode == "grammar" and self.lang == "tr")
        self.no_change = (not self.is_translation) and self.original.strip() == self.corrected.strip()

        # ── Üst bar ──
        top_bar = tk.Frame(self.root, bg=self.OVERLAY, height=32)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        if self.mode == "translate":
            target_names = {"tr": "Türkçe", "en": "English", "de": "Deutsch"}
            target_name = target_names.get(self.target_lang, self.target_lang)
            mode_text = f"→ {target_name}  (Çeviri)"
            mode_color = "#cba6f7"  # mor
        elif self.is_translation:
            mode_text = "TR → DE  (Çeviri)"
            mode_color = "#fab387"
        elif self.no_change:
            mode_text = "DE  Değişiklik yok"
            mode_color = self.GREEN
        else:
            mode_text = "DE  Düzeltme"
            mode_color = self.ACCENT

        self.mode_label = tk.Label(
            top_bar, text=mode_text,
            bg=self.OVERLAY, fg=mode_color, font=self.title_font,
        )
        self.mode_label.pack(side="left", padx=12)

        tk.Label(
            top_bar, text="Enter=Kabul  Esc=Iptal",
            bg=self.OVERLAY, fg="#6c7086", font=self.small_font,
        ).pack(side="right", padx=12)

        top_bar.bind("<Button-1>", self._start_drag)
        top_bar.bind("<B1-Motion>", self._do_drag)

        # ── Alt butonlar (önce pack — kesilmesin) ──
        btn_frame = tk.Frame(self.root, bg=self.BG)
        btn_frame.pack(side="bottom", fill="x", padx=12, pady=(2, 10))

        # ── Açıklama input'u (önce pack — kesilmesin) ──
        retry_row = tk.Frame(self.root, bg=self.BG)
        retry_row.pack(side="bottom", fill="x", padx=12, pady=(0, 4))

        self.hint_entry = tk.Entry(
            retry_row, font=self.text_font,
            bg=self.SURFACE, fg=self.FG,
            relief="flat", insertbackground=self.FG,
            selectbackground=self.ACCENT,
            borderwidth=0, highlightthickness=1,
            highlightbackground=self.OVERLAY,
        )
        self.hint_entry.pack(side="left", fill="x", expand=True, ipady=4)

        retry_btn = tk.Button(
            retry_row, text="⟳ Tekrar Çevir",
            bg="#fab387", fg="#1e1e2e",
            activebackground="#e5a780", activeforeground="#1e1e2e",
            font=tkfont.Font(family="Segoe UI", size=10, weight="bold"),
            relief="flat", cursor="hand2",
            padx=14, pady=3, borderwidth=0,
            command=self._retry,
        )
        retry_btn.pack(side="right", padx=(8, 0))

        # hint_entry'de Enter → tekrar gönder
        self.hint_entry.bind("<Return>", lambda e: self._retry())

        hint_label = tk.Frame(self.root, bg=self.BG)
        hint_label.pack(side="bottom", fill="x", padx=12, pady=(4, 0))

        tk.Label(
            hint_label, text="💬 Beğenmediysen talimat yaz, Tekrar Çevir'e bas:",
            bg=self.BG, fg="#a6adc8", font=self.small_font, anchor="w",
        ).pack(side="left")

        # ── İçerik (iki sütun — en son pack, kalan alanı kaplar) ──
        columns = tk.Frame(self.root, bg=self.BG)
        columns.pack(fill="both", expand=True, padx=12, pady=(8, 4))
        columns.columnconfigure(0, weight=1)
        columns.columnconfigure(1, weight=1)

        # Sol: Orijinal metin
        if self.mode == "translate":
            left_title = "Orijinal"
        elif self.lang == "tr":
            left_title = "Türkçe"
        else:
            left_title = "Orijinal"
        tk.Label(
            columns, text=left_title, bg=self.BG, fg="#a6adc8",
            font=self.title_font, anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))

        self.left_text = tk.Text(
            columns, wrap="word", font=self.text_font,
            bg=self.SURFACE, fg=self.FG,
            relief="flat", padx=10, pady=8,
            insertbackground=self.FG, selectbackground=self.ACCENT,
            borderwidth=0, highlightthickness=1,
            highlightbackground=self.OVERLAY,
        )
        self.left_text.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=(4, 0))

        # Sağ: Düzeltilmiş/Çeviri
        if self.mode == "translate":
            right_title = {"tr": "Türkçe", "en": "English", "de": "Deutsch"}.get(self.target_lang, self.target_lang)
        elif self.lang == "tr":
            right_title = "Almanca"
        else:
            right_title = "Düzeltilmiş"
        tk.Label(
            columns, text=right_title, bg=self.BG, fg="#a6adc8",
            font=self.title_font, anchor="w",
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.right_text = tk.Text(
            columns, wrap="word", font=self.text_font,
            bg=self.SURFACE, fg=self.FG,
            relief="flat", padx=10, pady=8,
            insertbackground=self.FG, selectbackground=self.ACCENT,
            borderwidth=0, highlightthickness=1,
            highlightbackground=self.OVERLAY,
        )
        self.right_text.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=(4, 0))

        columns.rowconfigure(1, weight=1)

        # Renklendirme tag'leri
        self.left_text.tag_configure("delete", foreground=self.RED, overstrike=True)
        self.right_text.tag_configure("insert", foreground=self.GREEN, underline=True)

        self._fill_texts()

        btn_style = dict(
            font=tkfont.Font(family="Segoe UI", size=10),
            relief="flat", cursor="hand2",
            padx=16, pady=5, borderwidth=0,
        )

        tk.Button(
            btn_frame, text="Iptal",
            bg=self.SURFACE, fg=self.FG,
            activebackground=self.OVERLAY, activeforeground=self.FG,
            command=self._cancel, **btn_style,
        ).pack(side="right", padx=(6, 0))

        can_accept = not self.no_change or self.is_translation
        if can_accept:
            tk.Button(
                btn_frame, text="Kabul Et",
                bg=self.ACCENT, fg="#1e1e2e",
                activebackground="#74c7ec", activeforeground="#1e1e2e",
                command=self._accept, **btn_style,
            ).pack(side="right")

        # Klavye — ana pencerede Enter = kabul, ama hint_entry'de Enter = tekrar
        self.root.bind("<Escape>", lambda e: self._cancel())
        self.root.protocol("WM_DELETE_WINDOW", self._cancel)
        # Enter sadece hint_entry'de değilken kabul etsin
        self.root.bind("<Return>", self._on_enter)
        self.root.focus_force()

    def _fill_texts(self):
        """Sol ve sağ panelleri doldur."""
        self.left_text.config(state="normal")
        self.right_text.config(state="normal")
        self.left_text.delete("1.0", "end")
        self.right_text.delete("1.0", "end")

        if self.is_translation:
            self.left_text.insert("end", self.original)
            self.right_text.insert("end", self.corrected, "insert")
        else:
            orig_segs, corr_segs = compute_word_diff(self.original, self.corrected)
            for i, (text, tag) in enumerate(orig_segs):
                prefix = " " if i > 0 else ""
                if tag == "equal":
                    self.left_text.insert("end", prefix + text)
                else:
                    self.left_text.insert("end", prefix + text, tag)
            for i, (text, tag) in enumerate(corr_segs):
                prefix = " " if i > 0 else ""
                if tag == "equal":
                    self.right_text.insert("end", prefix + text)
                else:
                    self.right_text.insert("end", prefix + text, tag)

        self.left_text.config(state="disabled")
        self.right_text.config(state="disabled")

    def _retry(self):
        """Açıklama ile tekrar Claude'a gönder."""
        hint = self.hint_entry.get().strip()
        if not hint:
            return

        # Sağ paneli "bekleniyor" yap
        self.right_text.config(state="normal")
        self.right_text.delete("1.0", "end")
        self.right_text.insert("end", "Bekleniyor...", "insert")
        self.right_text.config(state="disabled")
        self.root.update()

        # Claude'a orijinal metin + kullanıcı talimatı gönder
        try:
            if self.mode == "translate" and self.target_lang == "tr":
                self.corrected = translate_to_turkish(self.original, hint=hint)
            elif self.mode == "translate" and self.target_lang == "en":
                self.corrected = translate_to_english(self.original, hint=hint)
            else:
                self.corrected = correct_grammar(self.original, hint=hint)
        except Exception as e:
            self.right_text.config(state="normal")
            self.right_text.delete("1.0", "end")
            self.right_text.insert("end", f"Hata: {e}")
            self.right_text.config(state="disabled")
            return

        # Panelleri güncelle
        self.no_change = self.original.strip() == self.corrected.strip()
        self._fill_texts()
        self.hint_entry.delete(0, "end")

    def _on_enter(self, event):
        """Enter: hint_entry'deyse tekrar, değilse kabul."""
        if event.widget == self.hint_entry:
            return  # hint_entry kendi bind'ı ile _retry çağırıyor
        can_accept = not self.no_change or self.is_translation
        if can_accept:
            self._accept()
        else:
            self._cancel()

    # Sürükleme
    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event):
        x = self.root.winfo_x() + event.x - self._drag_x
        y = self.root.winfo_y() + event.y - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    def _accept(self):
        self.accepted = True
        self.root.destroy()

    def _cancel(self):
        self.accepted = False
        self.root.destroy()

    def show(self) -> bool:
        _tk_root.wait_window(self.root)
        return self.accepted


# ── Ana Akış ─────────────────────────────────────────────────────────────────
def _grab_selected_text():
    """Seçili metni clipboard üzerinden yakala. (text, old_clipboard) döndürür."""
    release_all_modifiers()
    time.sleep(0.1)

    old_clipboard = clipboard_get()

    send_keys("ctrl", "c")
    time.sleep(0.2)

    text = clipboard_get()

    if not text or not text.strip():
        return None, old_clipboard

    if text == old_clipboard:
        send_keys("ctrl", "a")
        time.sleep(0.1)
        send_keys("ctrl", "c")
        time.sleep(0.2)
        text = clipboard_get()

    if not text or not text.strip():
        return None, old_clipboard

    return text, old_clipboard


def _show_popup_and_paste(text, corrected, caret_x, caret_y, old_clipboard,
                          mode="grammar", target_lang="tr"):
    """Popup göster, kabul edilirse yapıştır."""
    popup = GrammarPopup(text, corrected, caret_x, caret_y, mode=mode, target_lang=target_lang)
    accepted = popup.show()

    if accepted and text.strip() != popup.corrected.strip():
        clipboard_set(popup.corrected)
        time.sleep(0.1)
        send_keys("ctrl", "v")
        time.sleep(0.1)
    else:
        clipboard_set(old_clipboard)


def on_grammar_hotkey():
    """Ctrl+Shift+D — Gramer düzeltme / TR→DE çeviri / =en ile TR→EN çeviri."""
    print("[Bilgi] Ctrl+Shift+D algilandi.", flush=True)
    caret_x, caret_y = get_caret_position()
    text, old_clipboard = _grab_selected_text()
    if not text:
        clipboard_set(old_clipboard)
        print("[Bilgi] Secili metin bulunamadi; once metni secin.", flush=True)
        return

    # =en etiketi varsa İngilizceye çevir
    clean_text, output_lang = _parse_output_lang(text)

    try:
        if output_lang == "en":
            corrected = translate_to_english(clean_text)
            mode = "translate"
            target = "en"
        else:
            corrected = correct_grammar(clean_text)
            mode = "grammar"
            target = "de"
    except Exception as e:
        print(f"[Hata] API hatasi: {e}", file=sys.stderr)
        messagebox.showerror("Gemini API hatası", str(e), parent=_tk_root)
        clipboard_set(old_clipboard)
        return

    _show_popup_and_paste(clean_text, corrected, caret_x, caret_y, old_clipboard,
                          mode=mode, target_lang=target)


def on_translate_hotkey():
    """Ctrl+Shift+S — Her zaman Türkçeye çeviri (Almanca veya İngilizce fark etmez)."""
    print("[Bilgi] Ctrl+Shift+S algilandi.", flush=True)
    caret_x, caret_y = get_caret_position()
    text, old_clipboard = _grab_selected_text()
    if not text:
        clipboard_set(old_clipboard)
        print("[Bilgi] Secili metin bulunamadi; once metni secin.", flush=True)
        return

    try:
        corrected = translate_to_turkish(text)
    except Exception as e:
        print(f"[Hata] API hatasi: {e}", file=sys.stderr)
        messagebox.showerror("Gemini API hatası", str(e), parent=_tk_root)
        clipboard_set(old_clipboard)
        return

    _show_popup_and_paste(text, corrected, caret_x, caret_y, old_clipboard,
                          mode="translate", target_lang="tr")


def main():
    global _main_thread_id, _tray_icon, _paused, _tk_root

    # Keep one Tcl/Tk interpreter alive for the whole app; dashboards/popups are Toplevels.
    _tk_root = tk.Tk()
    _tk_root.withdraw()

    if pystray is None or Image is None or ImageDraw is None or keyring is None:
        messagebox.showerror(
            "Gerekli paketler eksik",
            "Tepsi simgesi ve güvenli ayar saklama paketleri kurulu değil.\n\n"
            "PowerShell'de şu komutu çalıştırın:\n"
            "python -m pip install -r requirements.txt",
            parent=_tk_root,
        )
        _tk_root.destroy()
        _tk_root = None
        return

    if not show_dashboard():
        _tk_root.destroy()
        _tk_root = None
        return

    print("=" * 50)
    print("  LingoTap")
    print("=" * 50)
    print(f"  Ctrl+Shift+D  Duzeltme / TR→DE (=en ile TR→EN)")
    print(f"  Ctrl+Shift+S  Turkceye ceviri (DE/EN→TR)")
    print(f"  Ctrl+Shift+M  Ayarlar")
    print(f"  Ctrl+Shift+Q  Cikis")
    print(f"  Model:        {MODEL}")
    print("=" * 50)

    try:
        get_api_key()
        print("\nGemini API anahtari alindi; baglanti ilk istekte dogrulanacak.\n")
    except Exception as e:
        print(f"\nGemini API anahtar hatasi: {e}", file=sys.stderr)
        messagebox.showerror("Gemini API anahtar hatası", str(e), parent=_tk_root)
        _tk_root.destroy()
        _tk_root = None
        return

    user32 = ctypes.windll.user32
    mods = MOD_CTRL | MOD_SHIFT | MOD_NOREPEAT

    if not user32.RegisterHotKey(None, HOTKEY_GRAMMAR, mods, VK_D):
        messagebox.showerror("Kısayol kullanılamıyor", "Ctrl+Shift+D kaydedilemedi.", parent=_tk_root)
        _tk_root.destroy()
        _tk_root = None
        return
    if not user32.RegisterHotKey(None, HOTKEY_TRANSLATE, mods, VK_S):
        user32.UnregisterHotKey(None, HOTKEY_GRAMMAR)
        messagebox.showerror("Kısayol kullanılamıyor", "Ctrl+Shift+S kaydedilemedi.", parent=_tk_root)
        _tk_root.destroy()
        _tk_root = None
        return
    if not user32.RegisterHotKey(None, HOTKEY_QUIT, mods, VK_Q):
        user32.UnregisterHotKey(None, HOTKEY_GRAMMAR)
        user32.UnregisterHotKey(None, HOTKEY_TRANSLATE)
        messagebox.showerror("Kısayol kullanılamıyor", "Ctrl+Shift+Q kaydedilemedi.", parent=_tk_root)
        _tk_root.destroy()
        _tk_root = None
        return

    settings_registered = bool(user32.RegisterHotKey(None, HOTKEY_SETTINGS, mods, VK_M))
    if not settings_registered:
        print("UYARI: Ctrl+Shift+M kaydedilemedi; ayarlar icin uygulamayi yeniden baslatin.", file=sys.stderr)

    msg = ctypes.wintypes.MSG()
    try:
        # Ensure this thread has a message queue before the tray callback posts actions.
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        _main_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        _paused = False
        _tray_icon = _create_tray_icon()
        _tray_icon.run_detached()
        print("Kisayol bekleniyor... Tepsi simgesi hazir.\n")

        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_APP_TRAY_ACTION:
                if msg.wParam == TRAY_OPEN_SETTINGS:
                    show_dashboard()
                elif msg.wParam == TRAY_TOGGLE_PAUSE:
                    _paused = not _paused
                    _update_tray_status()
                    state = "duraklatildi" if _paused else "devam ediyor"
                    print(f"[Bilgi] Kisayollar {state}.", flush=True)
                elif msg.wParam == TRAY_EXIT:
                    print("Cikiliyor...")
                    break
                continue

            if msg.message != WM_HOTKEY:
                continue
            if _paused and msg.wParam in (HOTKEY_GRAMMAR, HOTKEY_TRANSLATE):
                print("[Bilgi] Kisayollar duraklatildi; devam etmek icin tepsi menusunu kullanin.", flush=True)
                continue
            if msg.wParam == HOTKEY_GRAMMAR:
                on_grammar_hotkey()
            elif msg.wParam == HOTKEY_TRANSLATE:
                on_translate_hotkey()
            elif msg.wParam == HOTKEY_SETTINGS:
                show_dashboard()
            elif msg.wParam == HOTKEY_QUIT:
                print("Cikiliyor...")
                break
    finally:
        user32.UnregisterHotKey(None, HOTKEY_GRAMMAR)
        user32.UnregisterHotKey(None, HOTKEY_TRANSLATE)
        user32.UnregisterHotKey(None, HOTKEY_QUIT)
        if settings_registered:
            user32.UnregisterHotKey(None, HOTKEY_SETTINGS)
        if _tray_icon is not None:
            _tray_icon.stop()
            _tray_icon = None
        _main_thread_id = 0
        if _tk_root is not None:
            try:
                _tk_root.destroy()
            except tk.TclError:
                pass
            _tk_root = None


if __name__ == "__main__":
    main()
