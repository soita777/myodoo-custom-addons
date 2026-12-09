{
    "name": "Pharmacy Operations",
    "version": "18.0.1.1.0",
    "summary": "Medicine catalog, batch quality status, and safe stock dispensing controls",
    "category": "Inventory/Inventory",
    "author": "Chebu",
    "license": "LGPL-3",
    "depends": ["stock", "product", "purchase", "sale_management", "point_of_sale"],
    "data": [
        "security/groups.xml",
        "views/product_views.xml",
        "views/lot_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
}
