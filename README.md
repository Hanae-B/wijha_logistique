# Module Odoo 19 – WIJHA : pièces automobiles, transport et KPI logistiques

## Version cible
Ce module est préparé pour **Odoo 19.0** (`version` du manifeste : `19.0.1.1.0`).

## Périmètre fonctionnel
WIJHA exerce une activité de vente de pièces automobiles et de prestations de transport. Le module complète les applications natives **Inventaire**, **Achats** et **Ventes** (`stock`, `purchase_stock`, `sale_management`, `sale_stock`) et ajoute une application dédiée **WIJHA Logistique** :

- **Catalogue & Alertes stock** (`models/product_template.py`, `views/product_template_views.xml`) :
  - Classification WIJHA (`spare_part`, `vehicle`, `transport_service`, `consumable`, `other`), marque, référence constructeur, compatibilité véhicules, garantie et suivi par numéro de série synchronisé avec `tracking='serial'`.
  - Seuil d'alerte (`wijha_min_stock_qty`), statut calculé (`Disponible`, `Stock critique`, `Rupture de stock`), filtres de recherche et bouton de génération d'activité de réapprovisionnement.
- **Ventes & Propagation vers l'expédition** (`models/sale_order.py`, `views/sale_order_views.xml`) :
  - Détection en temps réel des risques de rupture (`wijha_has_stock_shortage`) et alerte visuelle sur le devis/commande.
  - Option **Commande urgente** (`wijha_is_urgent`) et propagation automatique vers les bons de livraison (`stock.picking`) lors de `action_confirm()`.
- **Achats & Performance fournisseur** (`models/purchase_order.py`, `views/purchase_order_views.xml`) :
  - Objet de l'achat, demande interne, véhicule concerné, **Approvisionnement urgent** (priorisation de la réception) et calcul d'écart de délai fournisseur (`wijha_supplier_delay_days`).
- **Expéditions, Transport & KPI** (`models/stock_picking.py`, `views/stock_picking_views.xml`, `views/wijha_kpi_views.xml`) :
  - Validation bloquante sur transferts sortants lorsque l'option transport WIJHA est activée (immatriculation, chauffeur, kilométrage positif).
  - Suivi départ/arrivée (dates, kilométrage, distance parcourue, durée de trajet) et qualification des retards (`wijha_delay_reason`).
  - Indicateurs calculés : délai moyen de livraison (`wijha_delivery_lead_days`), livrée complète (`wijha_is_in_full`), **taux de service OTIF** (`wijha_otif_rate`), **taux de retard** (`wijha_delay_rate`), avec vues Graph & Pivot sous **WIJHA Logistique → KPI & Performance**.

## Installation / Mise à jour
1. Copier le dossier `wijha_logistique` dans le répertoire des addons personnalisés Odoo 19.
2. Redémarrer le service Odoo et mettre à jour le module (`-u wijha_logistique`) ou l'installer depuis le menu Applications.
