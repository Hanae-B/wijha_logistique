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
    wijha_is_received = fields.Boolean(
        string="Réceptionné",
        compute="_compute_wijha_supplier_delay",
        store=True,
        help="Indique si au moins une réception entrante a été validée pour cet achat.",
    )
    wijha_supplier_delay_days = fields.Float(
        string="Écart délai fournisseur (j)",
        compute="_compute_wijha_supplier_delay",
        store=True,
        aggregator="avg",
        help="Écart en jours entre la date prévue et la réception effective (positif = retard).",
    )

    @api.depends("date_planned", "picking_ids.state", "picking_ids.picking_type_code", "picking_ids.date_done")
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
                order.wijha_is_received = True
                order.wijha_supplier_delay_days = round(delta_days, 2)
            else:
                order.wijha_is_received = False
                order.wijha_supplier_delay_days = 0.0

    @api.model
    def _read_group(self, domain, groupby=(), aggregates=(), having=(), offset=0, limit=None, order=None):
        rows = super()._read_group(
            domain,
            groupby=groupby,
            aggregates=aggregates,
            having=having,
            offset=offset,
            limit=limit,
            order=order,
        )
        agg_list = list(aggregates)
        if "wijha_supplier_delay_days:avg" not in agg_list or not rows:
            return rows

        avg_idx = agg_list.index("wijha_supplier_delay_days:avg")
        gb_len = len(groupby)
        received_domain = list(domain) + [("wijha_is_received", "=", True)]
        received_rows = super()._read_group(
            received_domain,
            groupby=groupby,
            aggregates=["wijha_supplier_delay_days:avg"],
        )
        received_map = {
            tuple(row[:gb_len]): row[gb_len]
            for row in received_rows
        }

        adjusted = []
        for row in rows:
            key = tuple(row[:gb_len])
            row_list = list(row)
            row_list[gb_len + avg_idx] = received_map.get(key, None)
            adjusted.append(tuple(row_list))
        return adjusted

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
