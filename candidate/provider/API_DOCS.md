# Acme Data Provider — API Reference

> Version 1.4 · Last reviewed: 2025-11-02

Acme is our company-enrichment vendor. You look up a company by its web domain
and get back firmographic data.

## Base URL

```
http://127.0.0.1:8080
```

Start it locally with `python provider/server.py`. No auth in the local build.

## Rate limits

**100 requests/second.** Exceeding this returns `429 Too Many Requests` with a
`Retry-After` header (seconds).

## `GET /v1/enrich`

| Param    | Type   | Required | Description                |
| -------- | ------ | -------- | -------------------------- |
| `domain` | string | yes      | Company domain, e.g. `acme-corp.com` |

### Response `200 OK`

```json
{
  "domain": "acme-corp.com",
  "company_name": "Acme Corp Inc.",
  "industry": "Logistics",
  "employee_count": 340,
  "annual_revenue_usd": 47600000,
  "founded_year": 1998,
  "address": {
    "street": "1420 Oak St",
    "city": "Austin",
    "region": "TX",
    "country": "US",
    "postal_code": "78701"
  },
  "linkedin_url": "https://www.linkedin.com/company/acme-corp",
  "confidence": 0.91,
  "retrieved_at": "2025-11-02T10:14:03Z"
}
```

### Field reference

| Field                | Type    | Notes                                    |
| -------------------- | ------- | ---------------------------------------- |
| `domain`             | string  | Echoes the domain you asked for          |
| `company_name`       | string  | Legal or trading name                    |
| `industry`           | string  | Acme's own taxonomy                      |
| `employee_count`     | integer | Headcount estimate                       |
| `annual_revenue_usd` | integer | Revenue estimate in USD                  |
| `founded_year`       | integer |                                          |
| `address`            | object  | Primary registered address               |
| `linkedin_url`       | string  |                                          |
| `confidence`         | float   | 0.0–1.0, Acme's confidence in the match  |
| `retrieved_at`       | string  | ISO 8601 UTC, when Acme resolved the record |

### Errors

| Status | Body `error`      | Meaning                            |
| ------ | ----------------- | ---------------------------------- |
| `400`  | `missing_domain`  | `domain` param absent              |
| `404`  | `not_found`       | Domain not in Acme's index         |
| `429`  | `rate_limited`    | Over the rate limit                |
| `502`  | `upstream_error`  | Acme backend problem; safe to retry |

## `POST /v1/enrich/batch`

Look up to 25 domains in one call.

```json
{ "domains": ["acme-corp.com", "globex.io"] }
```

Response `200 OK`:

```json
{ "results": [ { "domain": "...", "company_name": "...", "...": "..." } ] }
```

Domains Acme can't resolve appear in `results` as `{"domain": "...", "error": "not_found"}`.

## `GET /health`

Returns `{"status": "ok"}`.

---

*Docs maintained by the Acme integrations team. File a ticket if something
looks wrong.*
