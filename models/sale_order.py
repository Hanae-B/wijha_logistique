from odoo import _, api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    wijha_transport_ref = fields.Char(string="Référence transport / dossier")
    wijha_vehicle_ref = fields.Char(string="Véhicule affecté / Immatriculation")
    wijha_delivery_instructions = fields.Text(string="Instructions de livraison")
    wijha_is_urgent = fields.Boolean(
        string="Commande urgente",
        default=False,
        tracking=True,
        help="Priorise le bon de livraison généré à la confirmation.",
    )
    wijha_has_stock_shortage = fields.Boolean(
        string="Risque de rupture",
        compute="_compute_wijha_has_stock_shortage",
    )
    wijha_shortage_details = fields.Text(
        string="Détail des manquants",
        compute="_compute_wijha_has_stock_shortage",
    )
    wijha_avg_delivery_days = fields.Float(
        string="Délai moyen de livraison (j)",
        compute="_compute_wijha_delivery_kpis",
        store=True,
        aggregator="avg",
    )
    wijha_on_time_delivery = fields.Boolean(
        string="Livrée à temps",
        compute="_compute_wijha_delivery_kpis",
        store=True,
    )

    @api.depends("state", "order_line.product_id", "order_line.product_uom_qty")
    def _compute_wijha_has_stock_shortage(self):
        for order in self:
            shortages = []
            if order.state != "cancel":
                for line in order.order_line:
                    product = line.product_id
                    if (
                        not line.display_type
                        and product
                        and product.type != "service"
                        and product.is_storable
                    ):
                        missing = line.product_uom_qty - max(product.free_qty, 0.0)
                        if order.state in ("draft", "sent") and missing > 0:
                            shortages.append(
                                _("%(product)s : demandé %(qty).2f, disponible %(avail).2f")
                                % {
                                    "product": product.display_name,
                                    "qty": line.product_uom_qty,
                                    "avail": product.free_qty,
                                }
                            )
                if order.state == "sale":
                    waiting_moves = order.picking_ids.filtered(
                        lambda p: p.picking_type_code == "outgoing"
                        and p.state in ("confirmed", "waiting")
                    ).move_ids.filtered(
                        lambda m: m.state in ("confirmed", "waiting", "partially_available")
                    )
                    for move in waiting_moves:
                        shortages.append(
                            _("%(product)s : en attente de réapprovisionnement (demande %(qty).2f)")
                            % {
                                "product": move.product_id.display_name,
                                "qty": move.product_uom_qty,
                            }
                        )
            order.wijha_has_stock_shortage = bool(shortages)
            order.wijha_shortage_details = "\n".join(shortages) if shortages else False

    @api.depends(
        "date_order",
        "picking_ids.state",
        "picking_ids.date_done",
        "picking_ids.wijha_is_delayed",
    )
    def _compute_wijha_delivery_kpis(self):
        for order in self:
            done_outgoing = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing"
                and p.state == "done"
                and p.date_done
            )
            if done_outgoing and order.date_order:
                delays = [
                    max((p.date_done - order.date_order).total_seconds() / 86400.0, 0.0)
                    for p in done_outgoing
                ]
                order.wijha_avg_delivery_days = round(sum(delays) / len(delays), 2)
                order.wijha_on_time_delivery = not any(
                    done_outgoing.mapped("wijha_is_delayed")
                )
            else:
                order.wijha_avg_delivery_days = 0.0
                order.wijha_on_time_delivery = False

    def action_confirm(self):
        res = super().action_confirm()
        for order in self:
            outgoing = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing"
                and p.state not in ("done", "cancel")
            )
            if outgoing:
                vals = {}
                if order.wijha_transport_ref:
                    vals["wijha_transport_reference"] = order.wijha_transport_ref
                if order.wijha_vehicle_ref:
                    vals["wijha_vehicle_registration"] = order.wijha_vehicle_ref
                if order.wijha_delivery_instructions:
                    vals["wijha_delivery_instructions"] = order.wijha_delivery_instructions
                if order.wijha_transport_ref or order.wijha_vehicle_ref:
                    vals["wijha_transport_operation"] = True
                if order.wijha_is_urgent:
                    vals["wijha_is_urgent"] = True
                    vals["priority"] = "1"
                if vals:
                    outgoing.write(vals)

            unready = outgoing.filtered(lambda p: p.state in ("confirmed", "waiting"))
            if unready:
                order.message_post(
                    body=_(
                        "Alerte WIJHA : stock insuffisant lors de la confirmation. "
                        "Transferts en attente de réapprovisionnement : %s."
                    )
                    % ", ".join(unready.mapped("name"))
                )
        return res
