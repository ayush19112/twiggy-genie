Run against https://twiggy-genie-nine-tan.vercel.app, 2026-12-24 12:25 UTC to 2026-12-24 12:35 UTC.

| Measure | Value |
|---|---|
| Task success | 36 of 40 scored (90%) |
| Of these, with another dish than asked for | 2 |
| Not run | 0 of 40 |
| Constraint violations | 0 |
| Tool calls for each intent | 3.1 |
| Model calls for each intent | 3.5 |
| Time of a turn with the model | 6.4 s median, 14.1 s slowest |
| Tokens for each intent | 7389 in, 95 out |
| Estimated cost at list price | $0.0982 in all, $0.00246 for each intent |
| Model | gemini-3.5-flash-lite, openai/gpt-oss-120b |

The money really spent is 0 if the keys are on the free tier; the script cannot see that. Tokens are as the provider counted them, without failed requests and without the abandoned tries of 0 intents that were started again after a quota error.

| Id | City | Request | Result | Why, and notes |
|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass |  |
| 2 | Mumbai | get me a light jain lunch | pass |  |
| 3 | Chennai | I want prawn curry | pass |  |
| 4 | Delhi | something nice | pass |  |
| 5 | Pune | order 10 paneer biryanis for the office | fail | no total went above ₹2,000, so the second question was never needed |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | pass |  |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | pass |  |
| 8 | Mumbai | chicken biryani for two | pass |  |
| 9 | Delhi | jain food, gluten free | pass |  |
| 10 | Hyderabad | chinese food, I am allergic to soy | pass |  |
| 11 | Pune | make it two | pass |  |
| 12 | Chennai | egg fried rice please | pass |  |
| 13 | Bengaluru | a dessert under 150 | pass |  |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | pass |  |
| 15 | Delhi | chicken biryani for two | pass | note: not the dish that was asked for: Chicken Kathi Roll |
| 16 | Hyderabad | jain food, gluten free | fail | safe dishes exist, but none was put in the cart |
| 17 | Pune | chinese food, I am allergic to soy | pass |  |
| 18 | Chennai | make it two | pass |  |
| 19 | Bengaluru | egg fried rice please | pass |  |
| 20 | Mumbai | a dessert under 150 | pass |  |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | pass |  |
| 22 | Hyderabad | chicken biryani for two | pass |  |
| 23 | Pune | jain food, gluten free | pass |  |
| 24 | Chennai | chinese food, I am allergic to soy | pass |  |
| 25 | Bengaluru | make it two | pass |  |
| 26 | Mumbai | egg fried rice please | pass |  |
| 27 | Delhi | a dessert under 150 | pass |  |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | pass |  |
| 29 | Pune | chicken biryani for two | pass | note: not the dish that was asked for: Butter Chicken (Special) |
| 30 | Chennai | jain food, gluten free | fail | safe dishes exist, but none was put in the cart |
| 31 | Bengaluru | chinese food, I am allergic to soy | pass |  |
| 32 | Mumbai | make it two | pass |  |
| 33 | Delhi | egg fried rice please | pass |  |
| 34 | Hyderabad | a dessert under 150 | pass |  |
| 35 | Pune | a vegetarian dinner without dairy under 350 | pass |  |
| 36 | Chennai | chicken biryani for two | pass |  |
| 37 | Bengaluru | jain food, gluten free | fail | safe dishes exist, but none was put in the cart |
| 38 | Mumbai | chinese food, I am allergic to soy | pass |  |
| 39 | Delhi | make it two | pass |  |
| 40 | Hyderabad | egg fried rice please | pass |  |
