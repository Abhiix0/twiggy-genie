# P08.5 manual acceptance

Use a disposable signed-in account and simulated orders. Keep credentials and confirmation links out of chat, recordings and screenshots.

1. After publication, match the Actions commit to the candidate SHA and check the server, web, browser and secrets results. Confirm the active commit on both dashboards. Check public `/healthz`, `/api/ready` and frontend `/api/session`.
2. On a supported desktop browser, open Genie, choose English (India) or Hindi (India), click the microphone and allow it when requested. Review and edit the transcript before sending. Try stopping and cancelling. Deny permission once and confirm typed chat works. Repeat those checks on a physical mobile device. [Speech recognition compatibility](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition)
3. Enable spoken replies and request your current cart or a recommendation. Check that the completed reply plays once, that Stop silences it, and that starting the mic interrupts playback. Confirm speech starts only after you enable it. Verify the chosen language and voice quality on each device. [Browser speech API guide](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API)
4. With a cart ready, request checkout. Speak an exact affirmative, review the editable transcript and send it. Confirm the order count stays unchanged. Approve the visible quote and any separate budget or high-value steps. Confirm exactly one simulated order exists.
5. Watch the inline card update while the order is active. Refresh or briefly go offline, then reconnect. On a separate simulated order, test early cancellation. Confirm preparation blocks cancellation and terminal cards remain visible after refresh.
6. After genuine delivery, check Home favourites and ask for your usual. Change your diet or saved allergens and confirm any incompatible history is omitted. Check another disposable account has independent history.
7. Run both official MCP smoke commands in the root README. In a signed-in or evaluator client, inspect the additive typed `meal_recommendations` tool.

Browser recognition support depends on the browser, device, language and network. Some implementations use a remote browser-operated speech service. Twiggy receives submitted text through the normal conversation flow.
