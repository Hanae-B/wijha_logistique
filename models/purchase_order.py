from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    wijha_purchase_purpose = fields.Selection(
        [
            ("spare_parts", "Approvisionnement en pièces automobiles"),
            ("consumables", "Achat de consommables / équipements"),
            ("transport_subcontracting", "Sous-traitance de transport"),
            ("other", "Autre"),
        ],
        string="Objet de l'achat",
        default="spare_parts",
    )
    wijha_request_ref = fields.Char(string="Référence de demande interne")
    wijha_vehicle_ref = fields.Char(
        string="Véhicule concerné / Immatriculation",
        help="À renseigner lorsqu'un achat concerne un véhicule ou une intervention précise.",
    )
    wijha_is_urgent = fields.Boolean(
        string="Approvisionnement urgent",
        default=False,
        tracking=True,
        help="Priorise la réception associée lors du traitement entrepôt.",
    )
    wijha_supplier_delay_days = fields.Float(
        string="Écart délai fournisseur (j)",
        compute="_compute_wijha_supplier_delay",
        store=True,
        aggregator="avg",
        help="Écart en jours entre la date prévue et la réception effective (positif = retard).",
    )

    @api.depends("date_planned", "picking_ids.state", "picking_ids.date_done")
    def _compute_wijha_supplier_delay(self):
        for order in self:
            done_in = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "incoming"
                and p.state == "done"
                and p.date_done
            )
            if done_in and order.date_planned:
                latest_done = max(done_in.mapped("date_done"))
                delta_days = (latest_done - order.date_planned).total_seconds() / 86400.0
                order.wijha_supplier_delay_days = round(delta_days, 2)
            else:
                order.wijha_supplier_delay_days = 0.0

    def button_confirm(self):
        res = super().button_confirm()
        for order in self:
            if order.wijha_is_urgent:
                incoming = order.picking_ids.filtered(
                    lambda p: p.picking_type_code == "incoming"
                    and p.state not in ("done", "cancel")
                )
                if incoming:
                    incoming.write({
                        "priority": "1",
                        "wijha_is_urgent": True,
                    })
        return res
