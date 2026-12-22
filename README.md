# EggyAI · Character Forge

**The Meathead Hour** is the original twin show in a local radio studio for solo and two-person scenes. Write the twins yourself, play a prepared scene, or ask a local model for one line at a time. This is an experimental standalone Windows preview. MANTRA stays independent.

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

## Voice A/B · The Leg Day Incident

Select **English** or **Dansk** in the main window before starting a scene. **Voice A/B** opens a separate six-line Grog and Evil Grog test. It leaves the current script and notes alone. Either side works independently. There is no API client in EggyAI, no key entry and no automatic upload.

1. **A** uses your current local Piper selections as starting points. Choose one matching ONNX voice for both roles or two at the same sample rate. Review the script, press **Approve + render A**, then **A Piper**. **Save A…** creates a new local WAV without overwriting existing files.
2. **B** accepts a local 16-bit mono or stereo PCM WAV up to 60 seconds and 12 MiB. For an optional developer comparison, check [Google's terms](https://ai.google.dev/gemini-api/terms) and the project tier in [AI Studio](https://aistudio.google.com/generate-speech). Use only an eligible free project for this test. Stop if payment or an upgrade is required. The browser has its own network policy. EggyAI cannot check billing, quotas or browser routing.
3. If you choose to share the fictional sample with Google, select two speakers. Try Algenib for Speaker 1 and Algieba for Speaker 2. Use **Copy script** for the labelled dialogue and **Copy style** separately for voice direction. These buttons only copy the fixed example to your clipboard. Review and generate in the browser, then download the WAV to a local disk.
4. Choose **Load B WAV…** and alternate **A Piper** and **B WAV**. Each starts at the beginning. Listen for the silence after the confession and the change in Evil Grog's voice on the final line. Both use 65% gain, not loudness matching. The imported file is left intact. Closing the window discards both in-memory previews.

## Cast a scene

1. Choose English or Danish first. Open **Cast & scene**. Pick two different hosts, or set Host 2 to **Solo**. **Random cast** keeps the current cast size. **Roll cast + scene** also picks a scenario.
2. Try **Trog** and **Stoner Dave** in **Missing chicken** for six lines. Change the situation, objectives, two complications or ending before pressing **Start scene**. **Custom** starts with a blank situation. Starting replaces the current script. **Classic twins** returns to the original unbounded editor. Changing language also returns to that editor and clears session voices.
3. Choose your existing local Qwen 2B setup. **AI reply** drafts one line. **Draft to end** requests one at a time until the director finishes, the limit is reached, a draft fails twice or you press **Stop**. Stop keeps completed lines. The time target estimates 150 words per minute plus pauses. The maximum line count is a hard limit. An early ending may be requested after repeated stalls. No automatic voice playback.
4. Type your own lines or double-click dialogue to edit. Undo the ending to try another take. Approve only the lines you want voiced. Changing the script invalidates earlier audio approval. Speaker, mood, pause and scene phase are stored separately from speech. Marked stage directions are rejected. Always review for unmarked narration. Effect and interruption metadata do not yet drive sound effects or overlapping voices.

Directed scenes keep literal examples on the profile card for copy detection. The model gets the character's voice, background and triggers, with interests and beliefs included when they match the situation or goal. If a phrase dominates three consecutive lines, the director brings a new event forward and leaves that exchange out of subsequent prompts. Your full script remains available to edit and play.

The studio recognises common English and Danish cues such as “Dave pauses” and “The mic picks up…”. If it detects narration it asks the same actor for a spoken line. This check is limited, so review the script before approval. After two repetitions or narration cues the studio pauses and can offer a labelled, hand-written director suggestion in the empty line editor. A second attempt missing its final punctuation also goes to the empty editor for review. Edit and press **Add line**, or clear the field and press **AI reply**. Neither path adds dialogue or starts speech automatically.

## Character sheets

Open **Cast & scene** after selecting Danish or English. A new sheet goes into Host 1 when you choose **Save locally**. You can later select it for either seat or a solo show.

- **New character** opens a blank sheet. Complete the starred fields on all three tabs. Name is limited to 32 characters, background to 320 and the other text fields to 160 each.
- **Radio hosts** opens an editable starter. Try Unit 9001, a rock DJ who used to dispense candy, or Nova Vale, a lighthouse keeper turned night host. You can rename each before saving.
- **Profile…** beside a cast selector edits a saved card or copies a built-in under a new name. The main window's **Profile** shows a read-only sheet. Start a scene to apply edits.
- **Generate…** uses the local model chosen under **Local setup**. Give a short idea in up to 480 plain text characters. Try “A retired Viking hosts a call-in show and wants his Bluetooth royalties.” Choose **Generate draft**. Only the idea and field instructions go to the model. Check the result and change any field before saving. Cancel stops generation or discards the draft. A malformed response can require a new attempt.

**Identity** covers role, background, appearance and personal goal. **Behaviour** covers beliefs, logic, triggers, an example situation and reaction, and boundaries. **On air** covers speech, sample dialogue, music and interests. For example, put “Offers a refund when someone cries” under reaction and “Your tears qualify for store credit.” under example line. The director uses the reaction as a pattern and checks against copying the example. Voice, logic, goal and boundaries stay in the prompt during a dialogue retry. The local model can still miss a rule.

Sheets live in the local SQLite database at %LOCALAPPDATA%\EggyAI\characters.sqlite. Older saved cards work with the optional fields left empty. Personal notes and relationships remain separate. The model cannot write to the library. A card has a default mood, rate and voice level. Live mood and Piper file selections only last for the session. Use one matching voice for the cast or pick one per actor.

Trog uses short, simple speech and refers to himself in the third person. In both studio modes the model gets one retry for a Trog line over eight words or containing a recognised first-person singular pronoun. A second mismatch pauses for editing. This applies only to AI drafts for the original Trog. Misunderstanding jargon and keeping his own speaking style rely on the model following the card.

This preview has six editable scenario templates. Scheduling, news, MANTRA control and larger casts are outside this prototype.

## Direct a scene

- Try **Dead air** with **World's Most Boring Man** and **Tin Foil DJ**. Change the situation to “the problem with microwaves” in **Cast & scene** or **DIRECTOR**. The scene switches to **Custom**. The director replaces the built-in sponsor goals, events and ending with prompts about the new problem. Fields you rewrote yourself stay in place. Review the fields in **Cast & scene**.
- Changing subjects partway through a directed scene keeps the script, speaker order, time budget and pinned facts. The model starts the new topic without the previous dialogue or event cues. To develop the same story while keeping that context, add a fact in **Scene memory** instead. **Reset scene** returns to the situation you started with.
- Try **Cast & scene** → **Grog** and **Trog** → **Protein ransom** → **Start scene**. In Danish the template is **Protein som løsesum**. Try six lines and **Draft to end**. Check whether the twins negotiate over three buckets of protein powder and how they use the stairs in the ending.
- Use **DIRECTOR** above the script to change what happens next. Use **Scene memory** to pin up to 160 characters of shared facts, such as “The lift is broken. The buckets are empty.” Changing the situation keeps these facts. Clear the field and confirm to unpin. New scenes, reset, language changes and exit clear the facts. They never update profiles or relationships.
- The field below the script is spoken dialogue. **Add line** inserts it as the named host. Leave it empty for **AI reply**. Only script lines go to speech. Review drafts for paraphrased instructions before approving them.
- Both modes keep the last two distinct director events attached to accepted lines. **Undo** rolls these cues back with the lines. A cue records what the director asked for, even if the actor missed it. The director can refocus on a neglected sentence in the situation and omit a background anecdote echoed in recent dialogue. Grog gets a short third-person speech prompt. These are local writing aids, and the model can still drift.

## Relationships

Start a two-host scene or open Classic twins, then click **Relationships** above the scene title. Each column describes how one host feels about the other. The same pair can host a different programme or swap seats and keep both perspectives. Solo scenes have no relationship context.

1. Try **Trog** and **Stoner Dave** in English. Give Trog high irritation and low trust toward Dave. Enter “Dave ate the chicken Trog saved for lunch.” Give Dave high friendship toward Trog and enter “Trog always shares his lunch.” Leave any rating unspecified to omit it.
2. Click **Save pair**. Start **Dead air** with the same pair and try **Draft to end**. Each host gets only their own perspective. Memories guide the opening exchange, including the first AI exchange after an intact Classic opening. Ratings continue to guide later turns. The model may ignore a cue. No extra inference runs.
3. Edit or clear any of the three 120-character event fields on each side. **Pause recall** keeps a perspective on disk and leaves it out of new prompts. **Reset side** clears one column. Click **Save pair** to apply changes or **Cancel** to discard them. Existing dialogue stays intact. Reset the scene to try the opening again.

Saving is explicit. No generated line or transcript is automatically saved as relationship history. The data is plain text in `%LOCALAPPDATA%\EggyAI\relationships.sqlite`, separate from character cards and personal notes, keyed by language and both character names. An empty pair creates no database. Keep secrets out of the editor.

## Classic twins

- Start in **Dansk** with **Stille tanker**. Read the script, click **Voice…** on Grog and select your Danish Piper `.onnx`. Keep the matching `.onnx.json` beside it. One voice plays both twins at different speeds. A second voice is optional and must match the language and sample rate. Press **Approve + render**, then **Listen**. Playback uses the default Windows device. Each line starts a fresh Piper process, so a scene may take a little while.
- For free dialogue choose **Open mic** or **Åben mikrofon**. Enter a situation, type the first line for Grog and press **Add line**. The twins take turns. **Undo** removes the last line. Switching scenes, resetting or changing languages replaces the script. Language changes also clear the voice selections.
- To improvise, use **Local setup** to choose a trusted local `llama-completion.exe` with its DLLs and a Qwen3.5 ChatML GGUF. The initial target is 2B Q4_K_M. Press **AI reply** for a single draft from the next actor. The prompt includes voice instructions, current mood, visible note, situation and up to five recent lines. **Undo** and retry to get a new take. A small model may misunderstand a role or return unusable text. Review every line. No speech is automatic.
- The first **AI reply** after a prepared opening gives the actor a concrete event to react to. In **Leg day** a robot vacuum swallows both sets of keys. Custom situations, pinned facts and **Open mic** skip the prepared events. You can edit the events in `shows.json`.
- The studio checks each twin’s last three turns and looks for pairs of words both twins keep repeating over six turns. When they get stuck, the model can get just the last line of dialogue and a new event or action. The script stays intact. A running joke already in the scene can temporarily drop out of the profile prompt. These word checks can miss paraphrases or catch a deliberate callback. **Add line** always lets you write your own.
- **Profile** shows each twin's character card. Edit `cast.json` or `shows.json` with the app closed to change the personalities or scripts. Keep the two actor keys and alternating turns. Prepared scripts are hand-written. In Classic twins, **AI reply** drafts one line at a time. An empty, overlong, malformed or repeated draft gets one local retry with a new seed and a shorter target. If both attempts fail, the studio shows the reason for the last rejection and leaves the script unchanged. You can always type a deliberate repeat.
- Keep writing past line 12. **Listen to** selects the whole conversation or the latest 1, 2, 6 or 12 lines. Review the indicated range, then use **Approve + render** and **Listen**. The first six lines or fewer are prepared before playback. Later groups render in memory as you listen. Slower machines may pause between groups. Stop cancels queued speech. Replay starts the selected range again and re-renders later groups. Changing the range or dialogue clears the approval. A shorter playback range leaves the full script and AI context intact.
- **Remember** saves the visible note for that character and language under `%LOCALAPPDATA%\EggyAI\notes.sqlite`. **Forget** clears it. Notes are plain text. Keep secrets out of them. A note you type can influence a draft immediately, even before you choose to save it. Only saved notes survive a restart.

## Boundaries

No player control, remote API, accounts, telemetry, automatic downloads or bundled models. The voice and text providers are separate local processes with your user permissions. Use trusted providers and a local temporary directory. They are outside MANTRA's ChickenShield rules. The llama adapter requests offline mode, CPU inference, two threads, 2048 tokens of context and at most 64 new tokens for dialogue. A character draft uses one longer call, limited to 640 new tokens and 120 seconds. It uses a temporary prompt file that is removed on normal completion. A crash may leave it behind. Voice clips stay in memory in the studio. Stop cancels the active job and discards late results. This preview provides no OS sandbox or resource quota.

## Development

Run `python -I -m unittest discover -s . -v` from the project directory. Windows CI uses synthetic audio and stand-in providers. It exercises the launcher, UI, script, memory isolation and cancellation. Model quality, actual voice performance and GPU use still need hands-on testing.

The local adapters, queue, launcher pattern and provider tests derive from [MANTRA’s BAWK FM experiment](https://github.com/caffinatedchicken/Mantra/tree/49c4fb28721d91b92bbfe41e099234eedea0ef12/experiments/bawk). Source is licensed under GPL-3.0-or-later. Separately installed runtimes, models and voices have their own terms.

*Artificial intelligence. Questionable judgement.*
