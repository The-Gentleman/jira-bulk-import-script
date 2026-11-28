#!/usr/bin/env python3
"""
Bulk-create laptop objects in Jira Service Management Assets (Jira Cloud).

All laptops share the same make/model, PO number, purchase date and warranty
date; only the serial number differs. Edit the CONFIG section below, then run:

    python add_laptops.py --dry-run                    # preview, nothing is created
    python add_laptops.py --serials-file one.txt       # test: create one laptop
    python add_laptops.py                              # create the objects

The script asks for your Jira email and API token when it starts. The token is
typed hidden, so it never appears on screen or in PowerShell's history. Create
a token at https://id.atlassian.com/manage-profile/security/api-tokens
(optional: set JIRA_EMAIL / JIRA_API_TOKEN environment variables to skip the
questions).

Requires: pip install requests
"""

import argparse
import getpass
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import requests

# ===========================================================================
# CONFIG - THE ONLY PART OF THIS FILE YOU SHOULD EDIT.
# FOR EACH NEW BATCH, EDIT ONLY THE LINES MARKED "EDIT" BELOW.
# ===========================================================================

# DO NOT EDIT - WHERE LAPTOPS LIVE IN ASSETS. CHANGE ONLY IF ASSETS IS RESTRUCTURED.
JIRA_SITE = "signant-assist.atlassian.net"
SCHEMA_NAME = "Signant Assist Assets"        # Assets object schema name
OBJECT_TYPE_NAME = "Laptop"     # Object type inside that schema

# KNOWN KEYS (reference only - the script does not read this list)
# ADD NEW KEYS TO THIS LIST WHEN YOU LOOK THEM UP.
#
# Some Laptop fields (Make, Model, Lifecycle Status, Hardware Spec) don't hold
# plain text. They link to another object in the Signant Assist Assets schema,
# so the script needs that object's key (SA-xxxxx) rather than its name. Copy
# the key you need from this list into SHARED_ATTRIBUTES below.
#
# To find a key that isn't listed: in Assets, open Signant Assist Assets, click
# the field's object type in the schema tree (e.g. Model), open the entry and
# copy its key. If the entry doesn't exist yet (e.g. a new model), create it
# first. Then add it here so the next person doesn't have to look it up.
#
#   Make - the manufacturer
#     SA-34219   Lenovo
#     SA-34216   Apple
#     SA-34217   Dell
#
#   Model - the specific laptop model
#     SA-44756   ThinkPad T14 Gen 7
#     SA-37906   MacBook Pro M5 (14-inch)
#
#   Lifecycle Status - where the laptop is in its life (stock, deployed, ...)
#     SA-34178   1 - New            (use for newly purchased laptops)
#
#   Hardware Spec - the specification tier of the laptop
#     SA-34171   used for the ThinkPad T14 Gen 7 batch (Oct 2026)
#     SA-34172   Mac                (used for the MacBook Pro M5 batch)
#
#   Purchase Reason / Deployment Reason - dropdowns, so use the text itself:
#     "New Hire"    laptop for a new starter
#     "Break-Fix"   replacement for a broken or faulty laptop

# EDIT - THE VALUES ON THE RIGHT, FOR EACH BATCH.
# DO NOT EDIT THE FIELD NAMES ON THE LEFT (E.G. "Make", "PO") - THEY MUST MATCH
# THE FIELD NAMES IN ASSETS EXACTLY.
#
# Values shared by every laptop. Date-and-time fields need
# YYYY-MM-DDTHH:00:00.000Z, in UTC. For noon US Eastern use T16 (EDT, mid-March
# to early Nov) or T17 (EST, rest of the year). For a field that links to
# another object (Make, Model, Lifecycle Status, Hardware Spec), use that
# object's key, such as "SA-12345", instead of plain text.
SHARED_ATTRIBUTES = {
    "Make": "SA-34216",               # Apple
    "Model": "SA-37906",              # MacBook Pro (14-inch, M5)
    "PO": "PO-SGL-07073",
    "Purchase date": "2026-10-19T16:00:00.000Z",
    "Warranty date": "2029-10-19T16:00:00.000Z",
    # Remove the "# " in front of a line to switch it on, then fill in its value.
    "Lifecycle Status": "SA-34178",
    "Hardware Spec": "SA-34172",
    # "Purchase Reason": "New Hire",     # or "Break-Fix"
    # "Deployment Reason": "New Hire",   # or "Break-Fix"
}

# DO NOT EDIT - THE NAME OF THE SERIAL NUMBER FIELD IN ASSETS.
SERIAL_ATTRIBUTE = "Serial Number"

# EDIT - ONE SERIAL PER LINE, IN QUOTES, WITH A COMMA AFTER EACH.
# ONE LAPTOP IS CREATED PER SERIAL. ALSO PUT THE FIRST SERIAL IN one.txt.
SERIAL_NUMBERS = [
    "MT4J3CPH02",
    "HGWFCFL9NK",
    "MWHFJCC6GX",
    "JGW42T72XJ",
    "D345YC7QVJ",
    "CK34PCV2VW",
]

# DO NOT EDIT - LAPTOPS IN ASSETS ARE LABELLED BY SERIAL NUMBER, SO NO NAME
# FIELD IS SET. (NAME_TEMPLATE IS UNUSED WHILE NAME_ATTRIBUTE IS None.)
NAME_ATTRIBUTE = None
NAME_TEMPLATE = "ThinkPad T14 Gen 7 - {serial}"

# ===========================================================================
# DO NOT EDIT ANYTHING BELOW THIS LINE.
# THIS IS THE CODE THAT TALKS TO JIRA. CHANGES HERE CAN BREAK THE SCRIPT.
# ===========================================================================


class AssetsClient:
    def __init__(self, site, email, token):
        self.session = requests.Session()
        self.session.auth = (email, token)
        self.session.headers.update({"Accept": "application/json",
                                     "Content-Type": "application/json"})
        workspace_id = self._get_workspace_id(site)
        self.base = f"https://api.atlassian.com/jsm/assets/workspace/{workspace_id}/v1"

    def _request(self, method, url, **kwargs):
        resp = self.session.request(method, url, timeout=30, **kwargs)
        if not resp.ok:
            raise RuntimeError(f"{method} {url} failed ({resp.status_code}): {resp.text}")
        return resp.json() if resp.content else None

    def _get_workspace_id(self, site):
        data = self._request("GET", f"https://{site}/rest/servicedeskapi/assets/workspace")
        values = data.get("values", [])
        if not values:
            raise RuntimeError("No Assets workspace found for this site.")
        return values[0]["workspaceId"]

    def find_schema_id(self, name):
        data = self._request("GET", f"{self.base}/objectschema/list")
        for schema in data.get("values", []):
            if schema["name"].lower() == name.lower():
                return schema["id"]
        raise RuntimeError(f"Object schema '{name}' not found.")

    def find_object_type_id(self, schema_id, name):
        types = self._request("GET", f"{self.base}/objectschema/{schema_id}/objecttypes/flat")
        for ot in types:
            if ot["name"].lower() == name.lower():
                return ot["id"]
        raise RuntimeError(f"Object type '{name}' not found in schema {schema_id}.")

    def get_attributes(self, object_type_id):
        """The object type's field definitions, keyed by lower-case field name."""
        attrs = self._request("GET", f"{self.base}/objecttype/{object_type_id}/attributes")
        return {a["name"].lower(): a for a in attrs}

    def find_by_key(self, key):
        """The Assets object with this key (e.g. SA-34216), or None."""
        data = self._request("POST", f"{self.base}/object/aql",
                             params={"maxResults": 1}, json={"qlQuery": f'Key = "{key}"'})
        values = data.get("values") or []
        return values[0] if values else None

    def serial_exists(self, object_type_name, serial_attr, serial):
        query = f'objectType = "{object_type_name}" AND "{serial_attr}" = "{serial}"'
        data = self._request("POST", f"{self.base}/object/aql",
                             params={"maxResults": 1}, json={"qlQuery": query})
        return bool(data.get("values"))

    def create_object(self, object_type_id, attributes):
        payload = {
            "objectTypeId": object_type_id,
            "attributes": [
                {"objectTypeAttributeId": attr_id,
                 "objectAttributeValues": [{"value": value}]}
                for attr_id, value in attributes.items()
            ],
        }
        return self._request("POST", f"{self.base}/object/create", json=payload)


def eastern_noon_hour_utc(day):
    """UTC hour of noon US Eastern on this day: 16 in daylight time, 17 otherwise."""
    # US daylight time runs from the second Sunday in March to the first Sunday in November.
    def nth_sunday(month, n):
        first = date(day.year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))
    return 16 if nth_sunday(3, 2) <= day < nth_sunday(11, 1) else 17


def clean_serials(raw):
    """Drop blank lines, spaces and lower case, e.g. ' mt4j 3cph02 ' -> 'MT4J3CPH02'."""
    return [re.sub(r"\s+", "", s).upper() for s in raw if s.strip()]


def check_values(client, attrs):
    """Check every shared value against Assets before anything is created.

    Returns (rows, errors, warnings). Each row is (field, value, description) for
    the batch summary - e.g. ("Make", "SA-34216", "Apple").
    """
    rows, errors, warnings, dates = [], [], [], {}
    for field, value in SHARED_ATTRIBUTES.items():
        attr = attrs[field.lower()]
        ref_type = attr.get("referenceObjectType") or {}
        value_type = (attr.get("defaultType") or {}).get("name")

        if attr.get("type") == 1 or attr.get("referenceObjectTypeId"):
            # A field that links to another object: the key must exist and be the right kind.
            try:
                obj = client.find_by_key(value)
            except RuntimeError:
                obj = None
            if not obj:
                errors.append(f'{field}: no object with key "{value}" exists in Assets.')
                rows.append((field, value, "NOT FOUND"))
                continue
            found_type = obj.get("objectType") or {}
            expected_id = str(attr.get("referenceObjectTypeId") or ref_type.get("id") or "")
            if expected_id and str(found_type.get("id")) != expected_id:
                errors.append(f'{field}: {value} is a {found_type.get("name")} ("{obj.get("label")}"), '
                              f'not a {ref_type.get("name") or field}. Check the key.')
            rows.append((field, value, obj.get("label", "")))

        elif value_type in ("DateTime", "Date"):
            try:
                when = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if value_type == "DateTime" and "T" not in value:
                    raise ValueError("Jira rejects a date-and-time field without the time")
            except ValueError:
                errors.append(f'{field}: "{value}" is not a valid date. '
                              f'Use this format: 2026-10-19T16:00:00.000Z')
                rows.append((field, value, "INVALID"))
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            dates[field.lower()] = when
            rows.append((field, value, when.strftime("%d %b %Y")))
            expected = eastern_noon_hour_utc(when.date())
            if value_type == "DateTime" and when.hour != expected:
                warnings.append(f"{field}: for noon US Eastern on this date use T{expected}:00:00.000Z "
                                f"(this has T{when.hour:02d}).")

        else:
            rows.append((field, value, ""))

    purchase, warranty = dates.get("purchase date"), dates.get("warranty date")
    if purchase and warranty and warranty <= purchase:
        errors.append("Warranty date must be after the purchase date.")
    return rows, errors, warnings


def serial_warnings(serials, make_label):
    """Barcode scanners often add an 'S' to the front of Apple serial numbers."""
    if "apple" not in make_label.lower():
        return []
    return [f"{s}: starts with S and is {len(s)} characters long. Scanners often add an S to "
            f"Apple serials - check it against the laptop's label."
            for s in serials if s.startswith("S") and len(s) in (11, 13)]


def print_summary(rows, count):
    print(f"\nBatch: {count} laptop(s) for {SCHEMA_NAME} > {OBJECT_TYPE_NAME}")
    width = max(len(field) for field, _, _ in rows)
    for field, value, description in rows:
        print(f"  {field.ljust(width)}  {value}" + (f"  ({description})" if description else ""))
    print()


def main():
    parser = argparse.ArgumentParser(description="Bulk-add laptops to Jira Assets.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be created without creating anything.")
    parser.add_argument("--serials-file",
                        help="Text file with one serial per line (overrides SERIAL_NUMBERS).")
    args = parser.parse_args()

    serials = SERIAL_NUMBERS
    if args.serials_file:
        with open(args.serials_file, encoding="utf-8") as f:
            serials = f.read().splitlines()
    serials = clean_serials(serials)
    if not serials:
        sys.exit("No serial numbers to add.")
    duplicates = sorted({s for s in serials if serials.count(s) > 1})
    if duplicates:
        sys.exit(f"Duplicate serial numbers in the input list: {', '.join(duplicates)}")

    # Ask for credentials unless they're already set. The token prompt hides what
    # is typed or pasted, so the token never lands on screen or in shell history.
    email = os.environ.get("JIRA_EMAIL") or input("Jira email: ").strip()
    token = os.environ.get("JIRA_API_TOKEN") or getpass.getpass(
        "Jira API token (hidden - paste it and press Enter): ").strip()
    if not email or not token:
        sys.exit("A Jira email and API token are both needed.")

    try:
        client = AssetsClient(os.environ.get("JIRA_SITE") or JIRA_SITE, email, token)
    except RuntimeError as e:
        if "(401)" in str(e):
            sys.exit("Jira didn't accept your email or API token (401). Check both, and that the "
                     "token hasn't expired or been revoked:\n"
                     "https://id.atlassian.com/manage-profile/security/api-tokens")
        raise
    schema_id = client.find_schema_id(SCHEMA_NAME)
    type_id = client.find_object_type_id(schema_id, OBJECT_TYPE_NAME)
    attrs = client.get_attributes(type_id)

    # Fail fast if any configured attribute name doesn't exist on the object type.
    needed = [SERIAL_ATTRIBUTE, *SHARED_ATTRIBUTES]
    if NAME_ATTRIBUTE:
        needed.append(NAME_ATTRIBUTE)
    unknown = [n for n in needed if n.lower() not in attrs]
    if unknown:
        sys.exit(f"Unknown attributes on '{OBJECT_TYPE_NAME}': {', '.join(unknown)}\n"
                 f"Available: {', '.join(sorted(attrs))}")

    # Check the values themselves, and show what each key means, before anything is created.
    rows, errors, warnings = check_values(client, attrs)
    make_label = next((d for f, _, d in rows if f.lower() == "make"), "")
    warnings += serial_warnings(serials, make_label)
    print_summary(rows, len(serials))
    for w in warnings:
        print(f"WARNING {w}")
    if errors:
        for e in errors:
            print(f"ERROR   {e}")
        sys.exit("\nNothing was created. Fix the errors above in add_laptops.py and run again.")
    if warnings:
        print()

    to_create, skipped = [], 0
    for serial in serials:
        if client.serial_exists(OBJECT_TYPE_NAME, SERIAL_ATTRIBUTE, serial):
            print(f"SKIP    {serial}: already exists in Assets")
            skipped += 1
        else:
            to_create.append(serial)
            if args.dry_run:
                print(f"DRY-RUN {serial}: would be created")

    if args.dry_run or not to_create:
        note = " (dry run - nothing was created)" if args.dry_run else ""
        print(f"\nDone. Created 0, skipped {skipped}, failed 0.{note}")
        return

    answer = input(f"\nCreate {len(to_create)} laptop(s) with the details above? Type y and press Enter: ")
    if answer.strip().lower() not in ("y", "yes"):
        sys.exit("Cancelled. Nothing was created.")

    created, failed = 0, 0
    for serial in to_create:
        values = {SERIAL_ATTRIBUTE: serial, **SHARED_ATTRIBUTES}
        if NAME_ATTRIBUTE:
            values[NAME_ATTRIBUTE] = NAME_TEMPLATE.format(serial=serial)
        try:
            obj = client.create_object(type_id, {attrs[k.lower()]["id"]: v for k, v in values.items()})
            print(f"CREATED {serial}: {obj.get('objectKey')}")
            created += 1
        except RuntimeError as e:
            print(f"FAILED  {serial}: {e}")
            failed += 1

    print(f"\nDone. Created {created}, skipped {skipped}, failed {failed}.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
