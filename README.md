# PAssist card catalog

Prepared custom state cards for [PAssist](https://github.com/frimtec/pikett-assist), the Android app that assists during on-call duty.

A custom state card polls a REST resource and shows a value and a traffic light on the PAssist overview, for example the status of a service you are on call for. Setting one up means knowing the URL, the JSON structure of the response, the field paths and the rules. This catalog collects cards that already work, so others can reuse them.

In PAssist, choose **Settings → Custom state cards → From catalog**, search or filter by country and category, and open a card. The editor opens with the card filled in. Adapt what the setup notes mention, test it and save it.

> Support for the catalog in the app is under development.

## Repository layout

```
cards/<country>/<company>/<id>.json   one template per file
schema/template.schema.json           format of a template
schema/index.schema.json              format of index.json
index.json                            generated, read by the app
scripts/catalog.py                    validation and index generation
tests/                                tests of the script
```

- `<country>` is the ISO 3166-1 alpha-2 code in lower case (`ch`, `de`), or `global` for cards that are not bound to a country.
- `<company>` is the company or provider in lower case, with `-` instead of spaces (`github`, `swiss-post`).
- `<id>` is the unique id of the card, the same as `meta.id`.

## Template format

```json
{
  "$schema": "../../../schema/template.schema.json",
  "schemaVersion": 1,
  "meta": { ... },
  "card": { ... }
}
```

The `$schema` member is optional. It lets editors such as IntelliJ IDEA and VS Code validate the file while you type.

### `meta`: information to find the card

| Member | Required | Description |
|---|---|---|
| `id` | yes | Unique id, lower case letters, digits and `-`. Equal to the file name. |
| `title` | yes | Name shown in the catalog, max. 60 characters. |
| `description` | yes | What the card shows, max. 300 characters. |
| `country` | yes | ISO 3166-1 alpha-2 code in upper case (`CH`), or `global`. |
| `company` | yes | Company or provider of the service, for example `GitHub`. |
| `category` | yes | One of `Status page`, `Monitoring`, `Ticketing`, `Cloud`, `Infrastructure`, `Messaging`, `Transport`, `Weather`, `Other`. |
| `tags` | no | Up to 10 search terms, lower case, for example `["git", "statuspage"]`. |
| `language` | yes | ISO 639-1 code of the texts the card shows, for example `en`. |
| `author` | yes | Your GitHub user name. |
| `requiresAuth` | yes | `true` if the resource needs credentials, for example a token in a request header. |
| `setupNotes` | yes | What users must change after the import: URL, header values and so on. |
| `documentation` | no | `https` link to the documentation of the API. |
| `minAppVersion` | no | Lowest PAssist version that supports all features the card uses, for example `1.12.0`. |
| `updated` | yes | Date of the last change, `YYYY-MM-DD`. |

### `card`: the card definition

The card uses the format of the PAssist settings export, without `id` and `enabled`. The app sets both on import. The field paths, formats, rules and operators are described in the [PAssist README](https://github.com/frimtec/pikett-assist#custom-state-cards).

The easiest way to create a template: set the card up in PAssist, test it, export the settings, and copy the card from the `custom_state_cards` entry of the export. Then remove `id` and `enabled`, and empty all header values.

## Rules for cards

- **No secrets.** Header values must be empty, and URLs must not contain tokens, passwords or personal data. Users enter credentials after the import. CI rejects header values.
- **`https` only** for the card URL, as in the app.
- **Public endpoints first.** Cards for services that anyone can use, such as public status pages, are the most useful. A card for a product that people install on their own servers is welcome too, with a placeholder host such as `https://jira.example.com` and setup notes that explain what to change.
- **Tested.** The card shows the expected traffic light in PAssist (editor action "Test").
- **Neutral.** No advertising, no tracking URLs.

## Contributing

1. Fork this repository and add your template under `cards/<country>/<company>/<id>.json`.
2. Validate it locally:
   ```
   pip install -r requirements.txt
   python3 scripts/catalog.py validate
   ```
3. Open a pull request and fill in the checklist. Do not edit `index.json`: it is generated after the merge.

The maintainer reviews every card before it is merged, because a card decides which server the app contacts.

CI runs the tests of the script and validates all templates on every pull request. After a merge to `main`, it regenerates `index.json` with the metadata, path and SHA-256 hash of every template, and commits it. The app checks the hash when it downloads a template.

## How the app uses the catalog

- The app downloads `index.json` only when the user opens the catalog, and a template only when the user taps it. Nothing is downloaded in the background.
- The search and the country and category filters work on the metadata in `index.json`. The filter values are taken from the cards in the index, so a new category or country needs no app change.
- Cards with a `minAppVersion` above the installed app version are not listed.
- Before the import, the app shows the description, the server the card contacts, the setup notes, whether credentials are needed, the author and the date of the last update.
- The app checks the SHA-256 hash of the template against `index.json`, accepts only paths below the catalog URL, and treats the template as untrusted: size limit, strict JSON, the limits of a normal card, and all header values removed.
- The card opens in the editor as a new card. It is saved only when the user saves it, after the same validation as a card entered by hand.
- An `index.json` `version` or a template `schemaVersion` above the one the app supports makes the app ask for an update. Increase them only for changes that older apps cannot read.

## Validation

`scripts/catalog.py` checks each template against `schema/template.schema.json` and adds the rules a JSON schema cannot express. It mirrors the validator of the app:

- syntax of the field paths
- regular expressions of `MATCHES` rules
- numeric operands of `LT`, `LE`, `GT` and `GE`
- file layout and unique ids

The regular expressions are compiled with Python, whose syntax is close to but not identical with Java. The app validates the card again when it is saved.

```
python3 scripts/catalog.py validate   # check all templates
python3 scripts/catalog.py index      # check and write index.json
python3 scripts/catalog.py check      # check and fail if index.json is not up to date
python3 -m unittest discover -s tests # tests of the script
```

## License

Apache License 2.0, see [LICENSE](LICENSE). By contributing a card you agree to publish it under this license.
