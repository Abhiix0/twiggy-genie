# P08.5 judge walkthrough

Use a disposable Hyderabad account with vegetarian preferences and a ₹900 default food budget. Start with an empty cart. Only show favourites after a real simulated order from this account has reached Delivered.

1. Sign in and show the small meal-picks strip on Home. Point out the current period and the actual dishes from the selected city. Keep the cuisine and filter controls in view.
2. In Genie, click the mic and say “Bhai, nine hundred rupees ke andar veg dikhao.” Adjust the transcript to `Bhai ₹900 ke andar veg dikhao` if needed. Show how the draft is editable and click Send. The same prompt works as typed text.
3. Open tool activity and show the catalogue results actually returned. Use `Dusra wala add kar do` to select the displayed second card. Use `Pehle wale ki quantity do kar do` for two portions when the total fits. Check the listed price first and use the current cart as evidence.
4. Demonstrate an over-limit quantity with the current dish and the active ₹900 cap, then verify the cart quantity remains unchanged. For allergen clarification, use a fresh chat with `Mujhe Jain khana chahiye, nuts nahi, ₹300 ke andar`, then `Dono nahi chahiye`. The budget and Jain restriction stay in effect.
5. Return to the existing cart and ask for `Checkout`. Review the final quote on screen. A spoken affirmative requests button approval. Click the displayed approval and show the one created order.
6. Follow the inline lifecycle and refresh to show resumption. Once it is Delivered, show the same genuine order in history and the eligible favourite on Home. If the simulator has already reached a later stage, explain the visible status from the stored timeline.
7. Open the official MCP client against the exact `/mcp` endpoint with a fresh evaluator bearer. Discover the tools and issue a read-only catalogue or meal recommendation request. Both local smoke modes using the default Bengaluru evaluator returned Biryani Express 31 (`R031`) and its Rasmalai (Large) (`D0769`). Keep the bearer outside the recording. [Client setup](p03-mcp.md)
