# Vote collector (free, about 10 minutes, one time)

Records every rating and poll tap from the email into a Google Sheet.

1. Create a Google Sheet named "Stockizen Daily - votes".
2. In the sheet: Extensions → Apps Script. Delete the sample code.
3. Paste `Code.gs` into the Code.gs file. Click + → HTML, name it `Thanks`,
   paste `Thanks.html`.
4. Select the `setup` function and click Run once (allow access when asked).
   This creates the Responses and Summary tabs.
5. Deploy → New deployment → type "Web app".
   Execute as: Me. Who has access: Anyone. Deploy, copy the Web app URL.
6. Paste that URL into `config/settings.yaml` as `collector_url`.

What readers see: they tap a face or a poll answer in the email, a branded
"Thanks" page opens, shows the live result (average rating or poll split) and
offers an optional one-line comment box.

Fake votes: link scanners in Outlook and company mail servers open links
automatically. The vote is saved by the page's script, which those scanners do
not run, and a second tap from the same browser updates the first vote.

The Summary tab shows average rating per issue, poll votes per option and the
latest comments. Apps Script's free quota (20,000 calls a day) covers a few
thousand readers.
