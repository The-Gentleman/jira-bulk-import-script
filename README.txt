JIRA LAPTOP SCRIPT - README
===========================

WHAT IT DOES
------------
add_laptops.py adds a batch of laptops to Jira Assets (Signant Assist Assets >
Laptop) in one go. Every laptop in a batch gets the same make, model, PO,
dates and other details; only the serial number differs. It runs as you,
using your own Jira API token, and never creates a laptop whose serial is
already in Assets.

Files in this folder:
  add_laptops.py   the script - batch details are entered at the top
  one.txt          the first serial of the batch, for the one-laptop test
  README.txt       this file


FIRST-TIME SETUP (ONCE PER PERSON)
----------------------------------
1. Copy this folder to your own Documents. Edit your copy, not the shared one,
   so your batch details can't overwrite someone else's.
2. Check Python is installed: in PowerShell, run   python --version
   If it isn't, install it from the Microsoft Store or ask IT.
3. In PowerShell, run   pip install requests
4. Create your own Jira API token at
   https://id.atlassian.com/manage-profile/security/api-tokens
   Treat it like a password: anyone who has it can act as you in Jira. Never
   put it in the script, email or chat, and never use someone else's.
   Revoke it there if it is ever exposed. Tokens expire (the date is shown
   on that page), so create a new one when yours does.
5. Note your folder's path: open the folder in File Explorer, click the
   address bar and copy it. You'll need it below.


RUNNING A BATCH
---------------
1. Open add_laptops.py in Notepad (right-click > Open with > Notepad).
   Edit only the lines marked EDIT in the settings at the top: the values in
   SHARED_ATTRIBUTES and the SERIAL_NUMBERS list. The KNOWN KEYS list there
   has the keys to use and explains how to write dates.
   Save, then close Notepad.
2. Open one.txt, replace its contents with the batch's first serial, and save.
3. Open PowerShell and go to your folder:
     cd "<your folder path>"
4. Dry run - previews the batch, creates nothing:
     python add_laptops.py --dry-run
   Each run asks for your Jira email and API token. Paste the token and
   press Enter - nothing appears while you paste, which is expected.
   Every run first shows a batch summary with the name behind each key
   (e.g. Make SA-34216 (Apple)) and checks the keys and dates. Read the
   names: they show whether you picked the right keys. Then check there is
   one DRY-RUN line per laptop.
5. Test with one laptop:
     python add_laptops.py --serials-file one.txt
   Type y and press Enter when asked to confirm. Open the new laptop in
   Assets and check every field, especially the dates.
6. Create the rest:
     python add_laptops.py
   Type y to confirm. The test laptop shows SKIP; the others show CREATED.

Serial numbers are tidied automatically: spaces are removed and letters
are capitalised.

What the results mean:
  ERROR     a key or date is wrong - nothing is created until it's fixed
  WARNING   worth checking (e.g. a date that isn't noon Eastern, or an
            Apple serial with an extra S from a barcode scanner), but the
            run can continue
  DRY-RUN   preview only, nothing created
  CREATED   added to Assets (the new key is shown)
  SKIP      that serial is already in Assets - check it's the right laptop
  FAILED    Jira rejected it - the reason is shown; the rest still run
  Cancelled you didn't type y at the confirmation - nothing was created


NEW MAKES OR MODELS
-------------------
Make, Model, Lifecycle Status and Hardware Spec need an Assets key (SA-xxxxx),
not a name. If one you need isn't in the KNOWN KEYS list in the script, find
it in Assets: Signant Assist Assets > the schema tree (e.g. Model) > open the
entry > copy its key. Create the entry first if it doesn't exist. Then send
the key to the owner of the shared folder so it's added for everyone.


TROUBLESHOOTING
---------------
  Jira didn't accept your email or API token (401)
      The email or token is wrong, or the token has expired or been revoked.
      Run again and re-enter them, or create a new token.
  can't open file 'add_laptops.py'
      PowerShell isn't in the script's folder. Run the cd command first.
  No module named 'requests'
      Setup step 3 was skipped. Run   pip install requests
  Unknown attributes ...
      A field name on the left in SHARED_ATTRIBUTES was changed. Use the
      exact names from the list the error prints.
  ERROR ... is a Model ("..."), not a Make. Check the key.
      A key was copied from the wrong list. Look it up again.
  ERROR ... no object with key "..." exists in Assets
      The key is mistyped, or the entry hasn't been created in Assets yet.
  ERROR ... is not a valid date / Warranty date must be after the purchase date
      Fix the date. Follow the date note in the script.
  Duplicate serial numbers in the input list
      The same serial appears twice in SERIAL_NUMBERS.
