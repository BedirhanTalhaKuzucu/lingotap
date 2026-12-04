# LingoTap

A Windows desktop utility that corrects or translates text selected in any application. It is not limited to Microsoft Teams: it copies the selected text, sends it to Google Gemini, and lets you review the result before replacing the original.

## Distribution status

- The Windows installer build configuration is in place, but no GitHub Release has been published yet.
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

The requirements install the system-tray packages (`pystray`, `Pillow`) and Windows credential-storage integration (`keyring`). Gemini requests use Python's standard library; no Google SDK is used.

> **No installer has been released yet.** Once the Windows release workflow is pushed to GitHub, maintainers can publish an unsigned installer by pushing a version tag. Users will download it from the repository's **Releases** page and will not need to install Python.

## First-time setup

The settings dashboard opens when the app starts:

1. Enter your own Gemini API key. See [Google AI Studio's API key guide](https://aistudio.google.com/docs/api-key).
2. Select a model.
3. Optionally choose **Test Connection**. This sends a short request to Gemini and may use a small amount of API quota.
4. Choose **Save and Start**. The dashboard closes and the app continues running in the Windows system tray.
5. Find the assistant icon in the taskbar notification area (or the hidden-icons `^` menu). Left-click it to open the settings dashboard. Right-click it to pause/resume shortcuts or exit.

The model preference is saved under `%LOCALAPPDATA%\LingoTap\settings.json`. The API key is saved in the current Windows user's Credential Manager, not in the installer or source repository. If you are upgrading from an older version, the dashboard can read the existing project `.env` key and save it to Credential Manager when you choose **Save and Start**. The old `.env` file is not deleted automatically; after confirming the new version works, remove the old key from that file and keep it private. The project's `.gitignore` excludes `.env` and `venv/` from Git.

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
- New app settings use Windows Credential Manager and `%LOCALAPPDATA%`. An older development `.env` file may still contain a plain-text key; keep it private and never include it in a commit or installer.
- The app uses Windows `RegisterHotKey` for shortcuts; it does not install a keyboard hook or keylogger.

## Troubleshooting

- **A shortcut does nothing:** Make sure the app is running, select text first, and use one of the shortcuts listed above. Another app may already use the same shortcut.
- **Connection error:** Reopen settings with `Ctrl+Shift+M`, check the API key and model, and try **Test Connection**. Request errors appear in a dialog.
- **`503 UNAVAILABLE`:** The selected model may be temporarily busy. Try again later or select another model.
- **`429` or a quota error:** Check your project's current usage and model limits in Google AI Studio. The app cannot display the total remaining quota for your Google project.

## Maintainers: publish a Windows release

The workflow at `.github/workflows/release-windows.yml` builds the app on a GitHub-hosted Windows runner. Run it manually from the GitHub **Actions** tab to create a test installer artifact without publishing a public release. Pushing a version tag builds the same **unsigned** installer and publishes it as a GitHub Release. The installer does not include `.env` or any user's API key.

Before the first public release:

1. Push the source code and workflow to the repository's default branch.
2. Choose and add a `LICENSE` file; without one, people can view the code but do not receive an open-source reuse license.
3. Test the installer on a clean Windows user account.
4. When ready, create and push a version tag, for example:

```powershell
git tag v0.1.0
git push origin v0.1.0
```

Pushing a `v*` tag triggers a public GitHub Release with `LingoTap-Setup-Windows-x64.exe`. The installer is not code-signed, so Windows SmartScreen may show a warning.

## Contributing and license

Contribution instructions and an open-source license have not been added yet. Choose a license and add a `LICENSE` file before inviting others to reuse or redistribute the project.
