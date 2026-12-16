# Module Odoo 19 – WIJHA : pièces automobiles, transport et KPI logistiques

## Version cible
Ce module est préparé pour **Odoo 19.0** (`version` du manifeste : `19.0.1.1.0`).

## Périmètre fonctionnel
WIJHA exerce une activité de vente de pièces automobiles et de prestations de transport. Le module complète les applications natives **Inventaire**, **Achats** et **Ventes** (`stock`, `purchase_stock`, `sale_management`, `sale_stock`) et ajoute une application dédiée **WIJHA Logistique** :

- **Catalogue & Alertes stock** (`models/product_template.py`, `views/product_template_views.xml`) :
  - Classification WIJHA (`spare_part`, `vehicle`, `transport_service`, `consumable`, `other`), marque, référence constructeur, compatibilité véhicules, garantie et suivi par numéro de série synchronisé avec `tracking='serial'` (en création, modification, import et formulaire).
  - Seuil d'alerte (`wijha_min_stock_qty`), statut calculé (`Disponible`, `Stock critique`, `Rupture de stock`), filtres de recherche et bouton de génération d'activité de réapprovisionnement sans duplication des activités ouvertes.
- **Ventes & Propagation vers l'expédition** (`models/sale_order.py`, `views/sale_order_views.xml`) :
  - Détection en temps réel des risques de rupture (`wijha_has_stock_shortage`) regroupée par produit et filtrée par entrepôt (`warehouse_id`).
  - Option **Commande urgente** (`wijha_is_urgent`), propagation automatique vers les bons de livraison (`stock.picking`) lors de `action_confirm()` et statut `wijha_on_time_delivery` tenant compte des livraisons partielles.
- **Achats & Performance fournisseur** (`models/purchase_order.py`, `views/purchase_order_views.xml`) :
  - Objet de l'achat, demande interne, véhicule concerné, **Approvisionnement urgent** (priorisation de la réception) et calcul d'écart de délai fournisseur (`wijha_supplier_delay_days`) excluant les achats non réceptionnés (`wijha_is_received`).
- **Expéditions, Transport, Cron & KPI** (`models/stock_picking.py`, `data/ir_cron_data.xml`, `views/stock_picking_views.xml`, `views/wijha_kpi_views.xml`) :
  - Validation bloquante sur transferts sortants lorsque l'option transport WIJHA est activée (immatriculation, chauffeur, kilométrage strictement positif).
  - Suivi départ/arrivée (dates, kilométrage, distance parcourue, durée de trajet), distinction entre date de validation (`date_done`) et date réelle de livraison client (`wijha_actual_delivery_datetime`), et qualification des retards (`wijha_delay_reason`).
  - Action planifiée (`ir.cron`) actualisant les retards des livraisons ouvertes et indicateurs calculés (`wijha_delivery_lead_days`, `wijha_is_in_full` par mouvement/produit/UoM/reliquat, `wijha_otif_rate`, `wijha_delay_rate`), avec vues Graph & Pivot sous **WIJHA Logistique → KPI & Performance**.

## Installation / Mise à jour
1. Copier le dossier `wijha_logistique` dans le répertoire des addons personnalisés Odoo 19.
2. Redémarrer le service Odoo et mettre à jour le module (`-u wijha_logistique`) ou l'installer depuis le menu Applications.
