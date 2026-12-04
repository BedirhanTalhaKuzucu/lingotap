# LingoTap

A Windows desktop utility that corrects or translates text selected in any application. It is not limited to Microsoft Teams: it copies the selected text, sends it to Google Gemini, and lets you review the result before replacing the original.

## Distribution status

- This project currently provides source code only. There is no downloadable Windows installer (`.exe`/Setup) yet.
- The app uses Windows APIs for global keyboard shortcuts and clipboard access; macOS and Linux are not supported.
- Each user must provide their own Gemini API key. No API key is included with the app.
- An open-source license has not been selected yet. Add a `LICENSE` file before publishing the repository as an open-source project.

## Requirements

- Windows 10 or 11
- Python for Windows, with Tkinter included
- Your own Google Gemini API key and an internet connection

Check that Python is installed by opening PowerShell and running:

```powershell
python --version
```

Check that Tkinter is available:

```powershell
python -m tkinter
```

The second command should open a small test window. If it does not, repair or reinstall Python with its Tcl/Tk component.

## Download and run

After the GitHub repository is published:

1. On the repository page, select **Code → Download ZIP**.
2. Extract the ZIP to a folder where your Windows user can write files (for example, a folder under Documents).
3. Open PowerShell in the extracted project folder.
4. Start the app:

```powershell
python -m pip install -r requirements.txt
python grammar_checker.py
```

The requirements install only the system-tray UI packages (`pystray` and `Pillow`); Gemini requests use Python's standard library, with no Google SDK.

> **No installer is available yet.** A future release can include a Windows installer under the repository's **Releases** page so users do not need to install Python or run commands.

## First-time setup

The settings dashboard opens when the app starts:

1. Enter your own Gemini API key. See [Google AI Studio's API key guide](https://aistudio.google.com/docs/api-key).
2. Select a model.
3. Optionally choose **Test Connection**. This sends a short request to Gemini and may use a small amount of API quota.
4. Choose **Save and Start**. The dashboard closes and the app continues running in the Windows system tray.
5. Find the assistant icon in the taskbar notification area (or the hidden-icons `^` menu). Left-click it to open the settings dashboard. Right-click it to pause/resume shortcuts or exit.

Settings are saved in a `.env` file in the project folder. The API key is stored there as **plain text**, not encrypted. Do not share or upload this file. The project's `.gitignore` excludes `.env` and `venv/` from Git.

Gemini API usage, quotas, and charges depend on your Google account and project. A consumer Gemini subscription does not necessarily include Gemini API usage; check the terms and current limits for your API project.

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+D` | Correct German text or translate Turkish text into German. |
| `Ctrl+Shift+D` with `=en` at the end of the selected text | Translate the text into English. Example: `Meeting tomorrow =en` |
| `Ctrl+Shift+S` | Translate selected German or English text into Turkish. |
| `Ctrl+Shift+M` | Reopen the settings dashboard. |
| `Ctrl+Shift+Q` | Exit the app. |
| Tray icon menu | Open settings, pause/resume shortcuts, or exit. |
| `Enter` | Accept the result in the review popup and paste it into the original app. |
| `Esc` | Cancel the result popup without replacing the selected text. |

Select the text before using a shortcut. Review the result in the popup before accepting it.

## Privacy and security

- Selected text is sent directly to the Google Gemini API. This app does not use the company's LiteLLM gateway.
- Do not put your API key in source code, screenshots, chat messages, or the public GitHub repository.
- The `.env` file is plain text and should stay on your own computer.
- The app uses Windows `RegisterHotKey` for shortcuts; it does not install a keyboard hook or keylogger.

## Troubleshooting

- **A shortcut does nothing:** Make sure the app is running, select text first, and use one of the shortcuts listed above. Another app may already use the same shortcut.
- **Connection error:** Reopen settings with `Ctrl+Shift+M`, check the API key and model, and try **Test Connection**. API errors are printed in the PowerShell window used to start the app.
- **`503 UNAVAILABLE`:** The selected model may be temporarily busy. Try again later or select another model.
- **`429` or a quota error:** Check your project's current usage and model limits in Google AI Studio. The app cannot display the total remaining quota for your Google project.

## Contributing and license

Contribution instructions and an open-source license have not been added yet. Choose a license and add a `LICENSE` file before inviting others to reuse or redistribute the project.
