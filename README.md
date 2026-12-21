# EggyAI · Character Forge

**The Meathead Hour** is a local, two-actor radio studio for Grog and Trog. Write the twins yourself, play a prepared scene, or ask a local model for one line at a time. This is an experimental standalone Windows preview. MANTRA stays independent.

> **Grog** — Keys live on floor now.
>
> **Trog** — Trog bring spare keys.

## Start on Windows

1. Extract the entire `EggyAI` folder into a trusted local directory. Keep both the folder and any model files away from network shares and cloud placeholders.
2. Already running BAWK FM with Piper? Put `EggyAI` beside the working `.venv` folder in the player directory. Leave the environment and model files in place. Double-click `EggyAI\Start-EggyAI.cmd`. The launcher looks inside EggyAI first, then in its parent. There is no system Python fallback.
3. For a fresh install, use Python 3.12 x64 with Tk and run the commands below from the extracted EggyAI directory. The first command is enough for the text editor. Only the optional second command installs speech dependencies and requires the internet.

~~~cmd
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install piper-tts==1.9.2
~~~

For text alone you can also start the script directly with `py -3.12 studio.py`. The interface uses English labels. Scenes, character cards, notes and model prompts support Danish and English.

## Try it

- Start in **Dansk** with **Stille tanker**. Read the script, click **Voice…** on Grog and select your Danish Piper `.onnx`. Keep the matching `.onnx.json` beside it. One voice plays both twins at different speeds. A second voice is optional and must match the language and sample rate. Press **Approve + render**, then **Listen**. Playback uses the default Windows device. Each line starts a fresh Piper process, so a scene may take a little while.
- For free dialogue choose **Open mic** or **Åben mikrofon**. Enter a situation, type the first line for Grog and press **Add line**. The twins take turns. **Undo** removes the last line. Switching scenes, resetting or changing languages replaces the script. Language changes also clear the voice selections.
- To improvise, use **Local setup** to choose a trusted local `llama-completion.exe` with its DLLs and a Qwen3.5 ChatML GGUF. The initial target is 2B Q4_K_M. Press **AI reply** for a single draft from the next actor. The prompt includes voice instructions, current mood, visible note, situation and up to five recent lines. **Undo** and retry to get a new take. A small model may misunderstand a role or return unusable text. Review every line. No speech is automatic.
- The first **AI reply** after a prepared opening gives the actor a concrete event to react to. In **Leg day** a robot vacuum swallows both sets of keys. Edit **Situation for the next AI line** to direct the scene yourself. Custom situations and **Open mic** skip the prepared events. You can edit the events in `shows.json`.
- The studio checks each twin’s last three turns and looks for pairs of words both twins keep repeating over six turns. When they get stuck, the model can get just the last line of dialogue and a new event or action. The script stays intact. A running joke already in the scene can temporarily drop out of the profile prompt. These word checks can miss paraphrases or catch a deliberate callback. **Add line** always lets you write your own.
- **Profile** shows each twin's character card. Edit `cast.json` or `shows.json` with the app closed to change the personalities or scripts. Keep the two actor keys and alternating turns. Prepared scripts are hand-written. Only **AI reply** calls a language model. An empty, overlong, malformed or repeated draft gets one local retry with a new seed and a shorter target. If both attempts fail, the studio shows the reason for the last rejection and leaves the script unchanged. You can always type a deliberate repeat.
- Keep writing past line 12. **Listen to** selects the whole conversation or the latest 1, 2, 6 or 12 lines. Review the indicated range, then use **Approve + render** and **Listen**. The first six lines or fewer are prepared before playback. Later groups render in memory as you listen. Slower machines may pause between groups. Stop cancels queued speech. Replay starts the selected range again and re-renders later groups. Changing the range or dialogue clears the approval. A shorter playback range leaves the full script and AI context intact.
- **Remember** saves the visible note for that character and language under `%LOCALAPPDATA%\EggyAI\notes.sqlite`. **Forget** clears it. Notes are plain text. Keep secrets out of them. A note you type can influence a draft immediately, even before you choose to save it. Only saved notes survive a restart.

## Boundaries

No player control, remote API, accounts, telemetry, automatic downloads or bundled models. The voice and text providers are separate local processes with your user permissions. Use trusted providers and a local temporary directory. They are outside MANTRA's ChickenShield rules. The llama adapter requests offline mode, CPU inference, two threads, 2048 tokens of context and at most 64 new tokens. It uses a temporary prompt file that is removed on normal completion. A crash may leave it behind. Voice clips stay in memory in the studio. Stop cancels the active job and discards late results. This preview provides no OS sandbox or resource quota.

## Development

Run `python -I -m unittest discover -s . -v` from the project directory. Windows CI uses synthetic audio and stand-in providers. It exercises the launcher, UI, script, memory isolation and cancellation. Model quality, actual voice performance and GPU use still need hands-on testing.

The local adapters, queue, launcher pattern and provider tests derive from [MANTRA’s BAWK FM experiment](https://github.com/caffinatedchicken/Mantra/tree/49c4fb28721d91b92bbfe41e099234eedea0ef12/experiments/bawk). Source is licensed under GPL-3.0-or-later. Separately installed runtimes, models and voices have their own terms.

*Artificial intelligence. Questionable judgement.*
