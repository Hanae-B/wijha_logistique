from odoo import _, api, fields, models
from odoo.tools import float_compare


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

    @api.depends(
        "state",
        "warehouse_id",
        "order_line.display_type",
        "order_line.product_id",
        "order_line.product_uom_qty",
        "order_line.product_uom_id",
        "picking_ids.state",
        "picking_ids.picking_type_code",
        "picking_ids.move_ids.state",
        "picking_ids.move_ids.product_id",
        "picking_ids.move_ids.product_uom_qty",
        "picking_ids.move_ids.product_uom",
    )
    def _compute_wijha_has_stock_shortage(self):
        for order in self:
            shortages = []
            if order.state in ("draft", "sent"):
                demanded_by_product = {}
                for line in order.order_line:
                    product = line.product_id
                    if (
                        not line.display_type
                        and product
                        and product.type != "service"
                        and product.is_storable
                        and line.product_uom_qty > 0
                    ):
                        qty_uom = line.product_uom_id._compute_quantity(
                            line.product_uom_qty, product.uom_id
                        )
                        demanded_by_product[product] = (
                            demanded_by_product.get(product, 0.0) + qty_uom
                        )

                for product, total_qty in demanded_by_product.items():
                    scoped_product = (
                        product.with_context(warehouse_id=order.warehouse_id.id)
                        if order.warehouse_id
                        else product
                    )
                    avail = scoped_product.free_qty
                    missing = total_qty - max(avail, 0.0)
                    if (
                        float_compare(
                            missing, 0.0, precision_rounding=product.uom_id.rounding
                        )
                        > 0
                    ):
                        shortages.append(
                            _(
                                "%(product)s : demandé %(qty).2f %(uom)s, "
                                "disponible %(avail).2f %(uom)s"
                            )
                            % {
                                "product": product.display_name,
                                "qty": total_qty,
                                "avail": avail,
                                "uom": product.uom_id.name,
                            }
                        )
            elif order.state == "sale":
                waiting_moves = order.picking_ids.filtered(
                    lambda p: p.picking_type_code == "outgoing"
                    and p.state not in ("done", "cancel")
                ).move_ids.filtered(
                    lambda m: m.state in ("confirmed", "waiting", "partially_available")
                )
                waiting_by_product = {}
                for move in waiting_moves:
                    product = move.product_id
                    qty_uom = move.product_uom._compute_quantity(
                        move.product_uom_qty, product.uom_id
                    )
                    waiting_by_product[product] = (
                        waiting_by_product.get(product, 0.0) + qty_uom
                    )
                for product, total_qty in waiting_by_product.items():
                    shortages.append(
                        _(
                            "%(product)s : en attente de réapprovisionnement "
                            "(demande %(qty).2f %(uom)s)"
                        )
                        % {
                            "product": product.display_name,
                            "qty": total_qty,
                            "uom": product.uom_id.name,
                        }
                    )

            order.wijha_has_stock_shortage = bool(shortages)
            order.wijha_shortage_details = "\n".join(shortages) if shortages else False

    @api.depends(
        "state",
        "date_order",
        "picking_ids.state",
        "picking_ids.picking_type_code",
        "picking_ids.date_done",
        "picking_ids.wijha_actual_delivery_datetime",
        "picking_ids.wijha_arrival_datetime",
        "picking_ids.wijha_is_delayed",
        "order_line.display_type",
        "order_line.product_id",
        "order_line.product_uom_qty",
        "order_line.qty_delivered",
        "order_line.product_uom_id",
    )
    def _compute_wijha_delivery_kpis(self):
        for order in self:
            outgoing = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing"
            )
            done_outgoing = outgoing.filtered(
                lambda p: p.state == "done" and p._get_wijha_effective_delivery_datetime()
            )
            open_outgoing = outgoing.filtered(
                lambda p: p.state not in ("done", "cancel")
            )
            if done_outgoing and order.date_order:
                delays = [
                    max(
                        (
                            p._get_wijha_effective_delivery_datetime() - order.date_order
                        ).total_seconds()
                        / 86400.0,
                        0.0,
                    )
                    for p in done_outgoing
                ]
                order.wijha_avg_delivery_days = round(sum(delays) / len(delays), 2)

                deliverable_lines = order.order_line.filtered(
                    lambda l: not l.display_type
                    and l.product_id
                    and l.product_id.type != "service"
                    and l.product_id.is_storable
                    and l.product_uom_qty > 0
                )
                all_lines_delivered = all(
                    float_compare(
                        line.qty_delivered,
                        line.product_uom_qty,
                        precision_rounding=line.product_uom_id.rounding,
                    )
                    >= 0
                    for line in deliverable_lines
                )
                order.wijha_on_time_delivery = bool(
                    not open_outgoing
                    and all_lines_delivered
                    and not any(done_outgoing.mapped("wijha_is_delayed"))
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
