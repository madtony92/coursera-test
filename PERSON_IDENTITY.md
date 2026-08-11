# Person identity key (email + name)

Build a third column `person_id` that uniquely identifies a client when:

- one person has several emails
- the name sometimes includes a middle/second name and sometimes does not
- the email local-part often looks like the person's name

## How it works

1. **Normalize** names and emails (lowercase, strip accents, split on punctuation/digits).
2. **Link rows** when:
   - they share the **same email**, or
   - their **names are compatible** (one is a subset of the other, e.g. `Ana Lopez` ⊂ `Ana Maria Lopez`) **and** the email local-parts reinforce the name (tokens like `ana`, `lopez` appear in the address).
3. **Cluster** linked rows with Union-Find.
4. Emit a stable key: `sorted_name_tokens__sha1prefix` (hash over the cluster's emails so order does not matter).

This avoids treating every distinct email or every name spelling as a new person, while still keeping two different "John Smith"s apart when their emails do not support a merge.

## Quick start

```bash
# Built-in demo
python build_person_key.py

# Your CSV (must have email + name columns; names configurable)
python build_person_key.py examples/clients.csv -o /tmp/clients_keyed.csv

python build_person_key.py data.csv --email-col Email --name-col FullName
```

### Pandas

```python
from person_identity import enrich_dataframe
import pandas as pd

df = pd.read_csv("clients.csv")
df = enrich_dataframe(df, email_col="email", name_col="name")
```

### Plain Python

```python
from person_identity import assign_person_ids

person_ids = assign_person_ids(df["email"], df["name"])
```

## Tests

```bash
python -m unittest test_person_identity.py -v
```

## Tuning

- `min_shared_name_tokens` (default `2`): requires first+last style overlap for name matches. Lower to `1` only if your names are very sparse.
- Corporate generic addresses (`info@`, `admin@`) contribute little because those tokens are filtered out; same-email linking still works.
- Homonyms (two people with the same name) are **not** merged unless emails provide supporting evidence.
