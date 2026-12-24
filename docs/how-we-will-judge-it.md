# How Tearsheet's results will be judged

Dated 24 December 2026.

This page was written before any of Tearsheet's ratings had been graded. It
says what will count as a pass and what will count as a failure, so that
the results cannot choose the marks.

An earlier README said results would be labelled "descriptive, not
conclusive" until 200 predictions had been graded at 12 months. This page
replaces that. No prediction had been graded when it was replaced.

## Words used on this page

*   **A prediction** is the Buy, Hold or Sell rating Tearsheet logs the
    first time a full report rates a company in any 30 days.
*   **The method version** is a number Tearsheet raises when the
    arithmetic behind a rating changes.
*   **The gap to peers** is the stock's total return over a time span,
    minus the average total return of its peers over the same time. The
    peers are the ones listed when the report was made.
*   **A hit** is a Buy whose gap to peers is above zero, a Sell whose gap
    is below zero, or a Hold whose gap is inside a band around zero. At 12
    months the band is between 5 and 25 percentage points either side. It
    is wider for a company whose report said it was more uncertain.
*   **The hit rate** is the share of predictions that were hits.
*   **Random ratings** are the same number of Buys, Holds and Sells, handed
    out at random. **"Always Hold"** rates every company Hold.
*   **A margin of error** on this page is always a 95% margin.
*   **The Log page** is the page in the app that lists every prediction
    and shows these results. **The author** is the person who publishes
    Tearsheet.

## The marks

| Mark | What it says |
|---|---|
| What is judged | The 12-month result of each batch. The 3- and 6-month results are shown and never judged. |
| The main test | Buys against Sells: the average gap to peers for Buys, minus the same for Sells, with its margin of error. Most ratings are Hold, so the Buys and Sells are where the method says something. |
| The second test | The hit rate against random ratings and against "always Hold", with its margin of error. |
| The label | One label for the whole log, out of five. Rule 4 gives them. |
| The price range | Each report gives a low-to-high price range. The range aims to hold the price 12 months later 80% of the time. Between 70% and 90% is fine. Outside that, the Log page says so beside the figure. |
| Never claimed | The author will never claim any of these: that Tearsheet's ratings beat the market; that a rating is advice; a result from a log made with edited rules; a total made by adding batches together; a result made by choosing which dates to count. |

## The five rules

Rules 2 and 4 were last changed on 24 December 2026, before any batch had a
result.

1.  **A batch** is the predictions made under one method version in one
    half-year (January to June, or July to December), counting each company's
    first one only. Its start date is the day of its earliest prediction. The
    author's two batches so far stay as they are: November 2026 under version
    3, and December 2026 under version 4.
2.  **Finished, judged and left out.** A batch is finished when every one
    of its predictions either has its 12-month grade or has been left out.
    A finished batch is judged if at least 30 of its Buys and at least 30
    of its Sells have a 12-month gap to peers. A finished batch with fewer
    is not judged, and the Log page says why. The floor of 30 and 30
    applies to passing as well as to failing.
    *   A prediction is left out when it has no 12-month grade and the
        latest market close the app holds is more than 60 days after the
        prediction's 12-month date. Once grading has run, that happens in
        one case today: the app holds no price for the company from after
        the prediction was made.
    *   A left-out prediction counts in neither test and has no gap to
        peers. Its row stays in the log and reads "Could not be graded".
        The batch's own line on the Log page says how many were left out.
    *   If a grade becomes possible later, the prediction is graded then,
        and its batch is worked out again with it.
    *   A company that was bought out or delisted is graded to its last
        price. It is left out only if the app holds no price for it from
        after the prediction was made.
    *   A prediction can have a 12-month grade and still have no gap to
        peers, when none of its peers has prices for that year. It does
        not count towards the 30 and is in neither test.
    *   A batch has one of five results:

        | Result | When |
        |---|---|
        | Pending | The batch is not finished. |
        | Not judged | It is finished, and fewer than 30 of its Buys or fewer than 30 of its Sells have a 12-month gap to peers. |
        | Passes | It is judged, and it passes both tests beyond the margin of error. |
        | Fails | It is judged, and Sells beat Buys beyond the margin of error. |
        | Unclear | It is judged, and it neither passes nor fails. |

        "Judged" always means one of the last three.
    *   A batch's result is worked out afresh from its grades each time the
        Log page shows it. Once a batch is finished, its result changes in
        two cases only: a left-out prediction is graded after all, or the
        grading rules or the code that applies them are changed. A change
        of the second kind shows in the repository's public history.
3.  **"Beyond the margin of error"** means the whole margin sits on one side
    of zero. Every margin on this page is a 95% margin. The main test is
    passed when the whole margin of Buys minus Sells is above zero. Sells
    beat Buys when the whole of that margin is below zero. For the second
    test, the low end of the hit rate's margin has to beat both random
    ratings and "always Hold".
4.  **One label for the whole log**, worked out from the batch results. The
    rows below are checked in order, and the first that applies is the
    label.

    | Order | Label | When |
    |---|---|---|
    | 1 | "Too early to tell" | The log is empty, or no batch is finished. |
    | 2 | "Works so far, after a failed batch" | The log has a failure date, and two batches that both started after that date have each passed both tests and started at least six months apart. |
    | 3 | "Does not work" | The log has a failure date. |
    | 4 | "Works so far" | Two batches have each passed both tests and started at least six months apart. Never shown on a log that has a failure date. |
    | 5 | "Cannot tell yet" | Anything else. This includes a log whose finished batches are all not judged. |

    *   A log gets a failure date in two ways. One: a batch fails. Two:
        three batches, none passes. A judged batch marks this second kind
        of failure when at least three judged batches started on or before
        it, the earliest of them started a year or more before it, and
        none of them has passed.
    *   The second kind counts every judged batch that started on or
        before that batch, and none that started after it. One pass among
        those counted stops it. It is marked only when no batch that
        started on or before that batch is still pending.
    *   The failure date is the latest start date among the batches that
        marked a failure. It is a start date, not the day the failure was
        found.
    *   A pass by a batch that started after the failure date does not
        stop the failure, even when that batch was judged first. It counts
        as the first of the two that earn the label back.
    *   If a batch that started after the failure date marks a new
        failure, the failure date becomes that batch's start date. Only
        batches that started after the new date can earn the label back.
    *   While a log has a failure date, plain "Works so far" is never
        shown on it. The label says "after a failed batch" after either
        kind of failure, and the sentence under the label says which kind.
    *   The label and the failure date are worked out again from the batch
        results each time. A failure date goes only if the result behind
        it changes, in one of the two cases rule 2 names.
    *   "Later" and "after" go by start date, which rule 1 sets, so they
        cannot be chosen afterwards. Months are counted on the calendar:
        16 November and 16 May are six months apart.
    *   A batch's own result is always shown on its own line.
5.  **Whose log.** The label on a person's Log page describes the log on that
    Mac. The README's sentence is about the author's own log and says so.

## What this means in dates, in the author's own log

*   Until the first batch is finished, which cannot be before November
    2027, the label is "Too early to tell".
*   After that it is "Cannot tell yet" unless a row above it in rule 4
    applies. "Does not work" could appear from November 2027.
*   The first two batches started a month apart. So for "Works so far",
    one of the two passing batches has to be a new one that starts on or
    after 7 May 2027, and the label cannot appear before 7 May 2028.
*   "Works so far, after a failed batch" cannot appear before 8 June 2028.
