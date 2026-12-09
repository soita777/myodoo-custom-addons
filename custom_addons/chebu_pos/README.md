# Chebu POS

Chebu POS is a standalone Odoo app that adds a lightweight register lifecycle and a cleaner POS login flow without replacing the standard Odoo POS engine. Its app entry is separate from Odoo's Point of Sale menu.

## What it does

- Adds four lightweight POS registers: Cashier 01, Cashier 02, Sales 01, and Sales 02.
- Adds Mumias Retail Cashier (BRC801) and Mumias Retail Sales (BRC802), initially authorized for the Odoo Administrator account.
- Tracks register availability, user assignment, session linkage, and lock state.
- Prevents two users from occupying the same register at the same time.
- Displays a modern register-selection experience before the standard POS login proceeds.
- Shows each storable product's on-hand quantity in the product-card information badge, using the POS warehouse.
- Keeps Odoo's native POS products, customers, payments, sessions, stock, and accounting flow intact.

## Payment validation workflow

Every **Cashier** register uses Odoo's standard POS payment screen. After
pressing **Payment**, the cashier selects a configured payment method and
presses **Validate** to complete the sale. Completed Cashier-register orders are
recorded as paid in Chebu order tracking.

On a **Sales** register, **Print & Send to Cashier** is available on the register page.
It saves the unpaid order and prints a receipt with a unique cashier QR code
before completing the handoff. The cashier scans that code to find the exact
pending order. Active Cashier-register users linked to that Sales register then
receive a POS notification, and the order appears in **Chebu POS > Orders**.
Navakholo Sales **BRS833** is linked to Navakholo Cashier **BRC822**. The order
remains visible in Transactions from both registers after payment, with its
original Sales register and receiving Cashier register shown for review. The
payment validation action is available while an order is awaiting payment.

The cashier group is `Chebu POS / Chebu POS Cashier`; assign it to cashier users
in Settings. The built-in Odoo Administrator receives the Chebu POS
Administrator role, which includes POS manager and cashier permissions.

## Chebu POS menus

- **Sales & Orders** is available to POS users. It opens the Chebu order
  register with filters for handoff status, register type, date, product,
  customer, salesperson, and cashier, plus grouping by status, register, user,
  or month. Cashier-only validation controls remain protected by the cashier
  group and server checks.
- **Configuration** is available to POS managers and opens register setup,
  including register type, assignment, POS configuration, and active status.
- **Reports & Exports** is available to cashiers and POS managers. It exports
  filtered Chebu orders to an Excel-friendly CSV with receipt and QR reference,
  customer, register, assigned staff, payment information, product quantities,
  totals, and validation timestamps.
- The Chebu POS app opens on a station overview with distinct cashier and
  order-taking station cards, current and previous operator details, logout
  time, and direct links to open the POS or review station transactions.

## Branch operations

Chebu POS and Inventory Ops use the operating branches **Mumias Branch**,
**Sabatia Branch**, and **Navakholo Branch** within the same Odoo company.
Point of Sale configurations, sales, purchases, stock transfers, deliveries,
accounting entries, and reports inherit a branch from their warehouse,
register, source document, or configured journal. Products and contacts remain
shared.

The initial branch records are seeded into Odoo's main company by
`chebu_inventory_movement/data/branches.xml`. Change its company reference
before installation or upgrade if the branches belong to another company. On
installation or upgrade, the module creates or activates **Mumias Wholesale**,
**Mumias Retail**, **Sabatia**, and **Navakholo** for that company. It maps the
three retail warehouses to Mumias Branch, Sabatia Branch, and Navakholo Branch;
Mumias Wholesale remains the shared source warehouse. Movement users receive
the stock-user role needed to prepare and validate internal transfers.
Warehouse setup requires an Inventory Administrator. The Movement
Administrator role grants system, inventory, POS, sales, purchase, and
accounting administration access.

Branch transfers use the active **Mumias Wholesale** warehouse as the source
and route to the retail warehouse linked to each branch. The module maps the
exact documented retail warehouse names to their matching branches. Movement
Administrators can review or change the links under **Chebu Inventory Ops →
Configuration → Branches**.

The Chebu Inventory Ops app opens on the operations dashboard. Quick Transfers
displays a setup warning if a required warehouse is missing or archived, with
links for an Inventory Administrator to review warehouses and for a Movement
Administrator to review branch links. Once configured, the wizard creates a
standard internal transfer for staff to add quantities and validate; it does
not move stock automatically.

For POS, sales, and purchase transactions to inherit the right branch, set
each POS configuration and sales warehouse to the branch warehouse, and use
that warehouse's incoming operation type for branch purchases. Assign the
branch to branch-specific accounting journals when applicable.

To restrict a staff account to one or more branches, open the Odoo user form,
turn off **Access All Branches**, assign the allowed branches, and select a
default branch. Accounts with **Access All Branches** enabled can see all
active branches in their allowed companies.

## Installation

1. Place the module in your custom addons directory.
2. Update the Odoo addons path if needed.
3. Install or upgrade Inventory Movement & Delivery Management and Chebu POS
   in the target database, then refresh the POS app.

## Register management

The register model stores:

- name
- code
- register type (Cashier or Sales)
- active flag
- status (Available, Active, Locked)
- current user
- active POS session
- associated POS configuration, where assigned

## Occupancy rules

- A register can only have one assigned user at a time.
- Backend validation blocks any second user from claiming an already active register.
- A locked register cannot be opened until it is reset by an administrator.
- Release logic clears the user and session when the session ends cleanly.

## POS workflow

Users select an available register at the POS login screen and then continue with the built-in Odoo POS flow. The selected register is linked to the active POS session, so native product browsing, checkout, payment, and receipt printing continue to work without duplicating Odoo's sales logic. POS orders remain linked to that register through their session and can be opened from the register's Transactions button. Closing the session releases the register for the next cashier while preserving the session link for transaction history.

## Security notes

The backend is the source of truth for register occupancy. Frontend validation is only a UX aid; it does not replace the server-side rules.

## Upgrade

When changing the register model or logic, update the module version and install the module again in the target database.

## Known limitations

- This module is designed as a register-management layer and does not replace standard Odoo POS features.
- The register list is intentionally lightweight; it is meant to be extended with Chebu-specific POS enhancements later.
