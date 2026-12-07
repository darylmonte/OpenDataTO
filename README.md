# Toronto Open Data Health Check

**Is each dataset on Toronto's open data portal refreshed as often as it says it is?**

Every dataset on [open.toronto.ca](https://open.toronto.ca/) states a refresh rate: daily, weekly, monthly, annually, "as available". Nothing checks that promise. This project does, every day. It publishes the result as a public web page, open data files and a feed you can subscribe to.

**Live report:** https://darylmonte.github.io/OpenDataTO/

## What it found (first run, 7 December 2026)

- **29** of the 242 active datasets with a fixed schedule are **behind** it. That leaves **88%** on schedule.
- **64** datasets refreshed "as available" have gone **over a year** without an update. Many still carry the July 2019 date from when they moved to the current portal.
- Those 93 datasets drew **26,268 dataset page views** in the last 12 months. So people are still looking at out-of-date data.
- The **fix-first list** ranks them by how many people they reach. Sidewalk Inventory tops it: about 4,100 page views a year, last refreshed 23 July 2019.
- On metadata, **144** active datasets can't be queried through the API, and **99** offer no open machine-readable format.

## What it checks

### Freshness

The check compares each dataset's stated `refresh_rate` with its `last_refreshed` date. Each dataset gets one status:

| Status | Rule |
|---|---|
| Behind schedule | Fixed schedule, and its last refresh is older than the window allows |
| On schedule | Fixed schedule, inside its window |
| No update in over a year | Refreshed "as available", with no refresh in 365 days |
| Updated within a year | Refreshed "as available", with a refresh in the last 365 days |
| Live feed (not checked) | `Real-time`: served from another system, so the catalogue date says little |
| Not refreshed by design | `Will not be Refreshed` |
| Retired | Flagged as retired by the portal |

These are the default windows, which you can change in `config.json`:

| Daily | Weekly | Monthly | Quarterly | Semi-annually | Annually |
|---|---|---|---|---|---|
| 7 days | 21 | 62 | 120 | 215 | 400 |

Short cycles get about two to three times their cadence. Long cycles get their cadence plus about a month. A dataset is flagged only when it is clearly late, not when it is a day or two behind.

### Metadata

Each active dataset scores one point per check, out of 8:

- has a description
- is tagged with a topic
- states a refresh rate
- names an owning division
- lists a contact email
- has a publish date
- offers an open machine-readable format
- can be queried through the CKAN datastore API

### Demand

Page views come from the City's own [Open Data Portal Usage](https://open.toronto.ca/dataset/open-data-web-analytics/) dataset. They are used to rank the fix-first list, so the out-of-date datasets that reach the most people come first.

## What it publishes

Everything goes into `docs/`, which GitHub Pages serves:

| File | What's in it |
|---|---|
| `index.html` | The report, in tabs: Overview, Fix first, Divisions, Schedules, Metadata, All datasets and About. Each tab has its own link (`#divisions`), and the dataset list keeps its filters in the link (`#datasets?status=behind`), so any view can be shared |
| `data/health.json` | Everything above as JSON |
| `data/datasets.csv` | One row per dataset: status, age, days late, page views, metadata score and what is missing |
| `data/divisions.csv` | One row per owning division |
| `data/history.csv` | One row per day, to follow the trend |
| `data/changes.json` | Datasets that fell behind, caught up, went a year without an update, or were added or retired |
| `feed.xml` | The same changes as an Atom feed, so a division or a journalist can subscribe |

## Run it yourself

You need Python 3.9 or newer. It uses only the standard library, so there is nothing to install.

```bash
python3 -m healthcheck --config config.json --out docs
```

Then open `docs/index.html`. Useful options:

- `--cache .cache` keeps API responses, so later runs work offline while you develop.
- `--no-usage` skips page views.
- `--today 2027-01-15` pretends it is another day, to test change detection.

To run the tests:

```bash
python3 -m unittest discover tests
```

## Use it for another CKAN portal

Every portal-specific detail lives in `config.json`:

- `ckan_api` is the portal's API root, ending in `/api/3/action/`.
- `place` is the city or region named in the headline, such as "29 Toronto datasets are behind…". Leave it empty to say just "datasets".
- `dataset_url` is the link pattern for a dataset page, with `{name}` as the placeholder.
- `fields` maps the portal's own field names: refresh rate, last refreshed, retired flag, owner, publish date, topics, formats and contacts. Portals without a `last_refreshed` field can set `"fallback_last_refreshed": "metadata_modified"`.
- `windows_days`, `external_rates` and `frozen_rates` must match the refresh-rate values the portal uses.
- `usage` is optional. Delete it if the portal doesn't publish its own analytics.

## Publish your own copy

1. Push this folder to a public GitHub repository.
2. In **Settings → Pages**, choose **Deploy from a branch**, then `main` and `/docs`.
3. In **Settings → Actions → General → Workflow permissions**, allow **Read and write**.
4. Open **Actions → Daily health check → Run workflow** to run it once. After that it runs every morning and commits the updated report.

GitHub pauses scheduled workflows in repositories with no activity for 60 days. The daily commit counts as activity, but check the Actions tab if the report stops updating.

## Limitations

- `last_refreshed` is the catalogue's own timestamp. A dataset can be current at its source while the catalogue date lags.
- Page views count visits to dataset pages on open.toronto.ca. They don't count API or bulk use.
- The thresholds are judgement calls. Change them in `config.json` and say so if you publish results.

## Ideas for next steps

- Check that each resource's download link still works.
- Send each division a monthly digest of its own datasets.
- Add status badges that dataset pages could embed.

## Licence

The code is under the MIT licence. The data in `docs/` contains information licensed under the [Open Government Licence – Toronto](https://open.toronto.ca/open-data-licence/).

This is an independent project. It is not produced, endorsed or maintained by the City of Toronto.
