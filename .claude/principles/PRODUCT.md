# Product principles

What NYC Eats is for, and how to choose when two good options conflict. The rulings behind each point are in `docs/adr/`; the words are in `GLOSSARY.md`.

Lines marked **(inferred)** were read from the code and history, not from anything the owner wrote. Owner: correct or delete them.

## Who it is for

Someone in New York choosing where to eat or order from, near home or near a friend. It is a personal, non-commercial guide that anyone may read. It answers:

1. What is good near here, for this kind of meal, at this price, open now?
2. Why does the guide say so?
3. What opened or closed since last month?

## Principles

1. **Best of, not everything.** Sit-down places in four boroughs, rated 4.2 or more on at least 20 reviews (ADR 0002, 0005). The page shows 4.5 and up unless asked.
2. **A category needs evidence.** Being returned by a "tasting menu" search is not proof of a tasting menu. Each card says why it has its label (ADR 0003, 0004).
3. **Unknown is not no.** Unknown hours are not "closed", an unread site is not "names no tasting menu", and a missing grade is not a bad one.
4. **Awards are badges, not points.** The page opens on the award winners, but no award changes the score (ADR 0006).
5. **A thin 4.9 does not beat a deep 4.7.** The score pulls each rating toward the average by 150 reviews of doubt.
6. **It costs nothing to run.** Google calls stop at 950 a month for each price line. No server, no paid lookup.
7. **Dates are shown.** Google details, a menu read and a health grade each carry the day they were checked.
8. **A question gets the whole guide.** Ask and the quick views search everything, and Ask says which words it did not understand.
9. **A thinner guide is a fault until proven otherwise.** The build refuses to lose more than 20% of its rows.

## The owner's calls

Change these only when the owner says so.

- Any live Google run, and anything that could spend money.
- The rating floor, the review floor and which kinds of place count as sit-down.
- The score method and what the page opens on.
- What counts as evidence for a category.
- Publishing Google's data at all, which the owner accepted against Google's terms (ADR 0001).

## Out of scope

- Collecting data from delivery apps. The page links to their own search instead.
- Accounts, comments or anything a visitor sends to a server. **(inferred)**
- Staten Island, for now.
- Writing to the owner's other repos. Code is shared by copying.
