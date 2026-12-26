# Stripe

Find, read, create and update Stripe customers, list payments and invoices, and start a workflow when a customer
is created or a payment succeeds. It signs in with a key an admin (or each person) pastes in; it cannot refund, pay
out or move money.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`get_balance`) | no | The account's balance (available and pending, per currency) and whether the key is a live or a test key. |
| **List customers** (`list_customers`) | no | Customers, newest first; with email, only those with that address. |
| **Search customers** (`search_customers`) | no | Customers matching a Stripe search query, e.g. name~"Acme" or email:"ana@example.com". |
| **Read a customer** (`get_customer`) | no | One customer by id (cus_...). |
| **Create a customer** (`create_customer`) | yes | Create a customer with an e-mail address, a name, a phone number and a description. |
| **Update a customer** (`update_customer`) | yes | Change a customer's e-mail address, name, phone number or description. |
| **List payments** (`list_payments`) | no | Payments (PaymentIntents), newest first; with customer, only that customer's. Amounts are in the currency's smallest unit (cents). |
| **List invoices** (`list_invoices`) | no | Invoices, newest first; with customer or status (draft, open, paid, uncollectible, void), only those. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New customer** (`new_customer`) | A customer created in Stripe. One a workflow creates counts too: a workflow this starts must not create another in the same place. |
| **Successful payment** (`new_payment`) | A payment that succeeded (the event payment_intent.succeeded; the payment is in data.object). |

## Set up Stripe (an admin, once)

1. In **Settings › Connectors › Stripe**, switch it on and save (it has no settings).
2. In the Stripe Dashboard, under **Developers › API keys**, click **Create restricted key** and give it only what
   the actions you use need: *Customers* write, *PaymentIntents* read, *Invoices* read, *Events* read and
   *Balance* read. Use a test-mode key (`rk_test_…`) while you build, and a live one only when the workflow is ready.
3. Paste the key with **Connect** (yours) or as the organisation's service connection (for triggers and schedules).

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Amounts are in the currency's smallest unit (`4900` is 49.00 EUR), and times are Unix seconds, as Stripe gives them.
- **Search customers** takes Stripe's search language (`name~"Acme"`, `email:"ana@example.com"`); new customers can
  take a minute to be found by search.
- **Successful payment** reads Stripe's `payment_intent.succeeded` events (Stripe keeps events for 30 days); the
  payment is in the event's `data.object`. Each trigger reads the newest 100 on each check.
- *Check the connection* reads the balance, which tells whether the key is a live or a test key (`livemode`).
