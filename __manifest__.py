{
    'name': 'WIJHA - Pièces automobiles et transport',
    'version': '19.0.1.1.0',
    'category': 'Supply Chain/Inventory',
    'summary': 'Gestion des pièces automobiles, alertes stock, transport et KPI WIJHA',
    'description': """
Extension métier pour WIJHA : vente de pièces automobiles et prestations de transport.
Complète les applications natives Inventaire, Achats et Ventes :
- Fiche article enrichie (type WIJHA, marque, référence constructeur, compatibilité, garantie, seuil d'alerte).
- Détection des risques de rupture et alertes de réapprovisionnement.
- Propagation automatique des données transport Vente -> Bon de livraison.
- Contrôle chauffeur/véhicule, suivi des trajets, gestion de l'urgence et des retards.
- Tableaux de bord KPI (Taux OTIF, taux de retard, délai moyen de livraison).
    """,
    'author': 'WIJHA Logistique',
    'depends': ['stock', 'purchase_stock', 'sale_management', 'sale_stock', 'mail'],
    'data': [
        'data/ir_cron_data.xml',
        'views/product_template_views.xml',
        'views/purchase_order_views.xml',
        'views/sale_order_views.xml',
        'views/stock_picking_views.xml',
        'views/wijha_kpi_views.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
