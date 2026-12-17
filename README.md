# Ember

Built for WeMakeDevs Winter Hacks (AWS Bharat Builds Tour, Dec 17-20, 2026).

## Problem

Winter donation drives fail on coordination, not generosity. Two volunteers claim the same bundle, a shelter's need changes mid-route, and stock counts drift. Ember treats this as a correctness problem: every claim is an atomic transaction, and stock is always accounted for.

## Core idea

- Shelters post needs (item, quantity, urgency).
- Collection points hold stock.
- Volunteers claim a bundle for a shelter. Exactly one concurrent claimer wins.
- Invariant: `available + reserved + delivered = donated`, always.


## Architecture

```
Frontend (Amplify / S3)
        |
   API Gateway
        |
     Lambda  --->  DynamoDB  --Streams-->  Lambda  --->  SNS
        |
  Step Functions (claim lifecycle)
        |
     Bedrock (donation intake, optional)
```

Infrastructure is defined with AWS SAM. CI runs on GitHub Actions.

## Repo layout

```
ember/
  infra/        SAM template
  backend/      Lambda handlers and allocation logic
  frontend/     Web app
  tests/        Unit and concurrency stress tests
  scripts/      Seed data, utilities
  docs/         API spec, architecture, demo notes
```
