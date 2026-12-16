from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class StockPicking(models.Model):
    _inherit = "stock.picking"

    wijha_transport_operation = fields.Boolean(
        string="Livraison liée à une prestation de transport WIJHA",
        default=False,
        help="À cocher lorsque ce transfert sortant est associé à une prestation de transport.",
    )
    wijha_vehicle_registration = fields.Char(string="Immatriculation du véhicule")
    wijha_driver_name = fields.Char(string="Nom du chauffeur")
    wijha_driver_phone = fields.Char(string="Téléphone du chauffeur")
    wijha_transport_reference = fields.Char(string="Référence du dossier de transport")
    wijha_delivery_instructions = fields.Text(string="Instructions de livraison")
    wijha_is_urgent = fields.Boolean(
        string="Livraison urgente",
        default=False,
        help="Indique un traitement prioritaire WIJHA (conservé après validation pour les KPI).",
    )
    wijha_odometer = fields.Float(string="Kilométrage au départ (km)")
    wijha_arrival_odometer = fields.Float(string="Kilométrage à l'arrivée (km)")
    wijha_departure_datetime = fields.Datetime(string="Date et heure de départ")
    wijha_arrival_datetime = fields.Datetime(string="Date et heure d'arrivée")
    wijha_actual_delivery_datetime = fields.Datetime(
        string="Date réelle de livraison client",
        help="Date effective de remise au client, distincte de la date de validation du transfert dans Odoo.",
    )
    wijha_distance_km = fields.Float(
        string="Distance parcourue (km)",
        compute="_compute_wijha_transport_metrics",
        store=True,
        aggregator="sum",
    )
    wijha_transit_hours = fields.Float(
        string="Durée du trajet (h)",
        compute="_compute_wijha_transport_metrics",
        store=True,
        aggregator="avg",
    )
    wijha_delay_reason = fields.Selection(
        [
            ("none", "Aucun retard"),
            ("stockout", "Rupture de stock / attente réapprovisionnement"),
            ("carrier", "Indisponibilité véhicule / chauffeur"),
            ("traffic", "Aléas routiers / trafic"),
            ("customer", "Report demandé par le client"),
            ("other", "Autre"),
        ],
        string="Motif de retard",
        default="none",
    )
    wijha_delay_notes = fields.Text(string="Commentaire incident / retard")

    # Indicateurs de performance (KPI)
    wijha_delivery_lead_days = fields.Float(
        string="Délai livraison (j)",
        compute="_compute_wijha_kpi_metrics",
        store=True,
        aggregator="avg",
        help="Délai en jours entre la commande (ou création du transfert) et la livraison réelle.",
    )
    wijha_is_delayed = fields.Boolean(
        string="En retard",
        compute="_compute_wijha_kpi_metrics",
        store=True,
    )
    wijha_is_in_full = fields.Boolean(
        string="Livrée complète (In-Full)",
        compute="_compute_wijha_kpi_metrics",
        store=True,
    )
    wijha_is_otif = fields.Boolean(
        string="OTIF (À temps & complet)",
        compute="_compute_wijha_kpi_metrics",
        store=True,
    )
    wijha_otif_rate = fields.Float(
        string="Taux de service OTIF (%)",
        compute="_compute_wijha_kpi_metrics",
        store=True,
        aggregator="avg",
    )
    wijha_delay_rate = fields.Float(
        string="Taux de retard (%)",
        compute="_compute_wijha_kpi_metrics",
        store=True,
        aggregator="avg",
    )

    def _get_wijha_effective_delivery_datetime(self):
        """Retourne la date réelle de livraison au client (distincte de date_done si renseignée)."""
        self.ensure_one()
        return (
            self.wijha_actual_delivery_datetime
            or self.wijha_arrival_datetime
            or self.date_done
        )

    @api.depends(
        "wijha_odometer",
        "wijha_arrival_odometer",
        "wijha_departure_datetime",
        "wijha_arrival_datetime",
    )
    def _compute_wijha_transport_metrics(self):
        for picking in self:
            if (
                picking.wijha_odometer > 0
                and picking.wijha_arrival_odometer > 0
                and picking.wijha_arrival_odometer >= picking.wijha_odometer
            ):
                picking.wijha_distance_km = round(
                    picking.wijha_arrival_odometer - picking.wijha_odometer, 2
                )
            else:
                picking.wijha_distance_km = 0.0

            if (
                picking.wijha_departure_datetime
                and picking.wijha_arrival_datetime
                and picking.wijha_arrival_datetime >= picking.wijha_departure_datetime
            ):
                hours = (
                    picking.wijha_arrival_datetime - picking.wijha_departure_datetime
                ).total_seconds() / 3600.0
                picking.wijha_transit_hours = round(hours, 2)
            else:
                picking.wijha_transit_hours = 0.0

    @api.depends(
        "state",
        "picking_type_code",
        "date_done",
        "wijha_actual_delivery_datetime",
        "wijha_arrival_datetime",
        "date_deadline",
        "scheduled_date",
        "create_date",
        "sale_id.date_order",
        "backorder_ids",
        "backorder_ids.state",
        "move_ids.product_id",
        "move_ids.product_uom",
        "move_ids.product_uom_qty",
        "move_ids.quantity",
        "move_ids.state",
    )
    def _compute_wijha_kpi_metrics(self):
        now = fields.Datetime.now()
        for picking in self:
            target_dt = picking.date_deadline or picking.scheduled_date
            effective_dt = picking._get_wijha_effective_delivery_datetime()
            if picking.state == "done" and effective_dt:
                start_dt = picking.sale_id.date_order or picking.create_date
                if start_dt:
                    lead_days = max(
                        (effective_dt - start_dt).total_seconds() / 86400.0, 0.0
                    )
                    picking.wijha_delivery_lead_days = round(lead_days, 2)
                else:
                    picking.wijha_delivery_lead_days = 0.0

                is_delayed = bool(target_dt and effective_dt > target_dt)
                active_moves = picking.move_ids.filtered(
                    lambda m: m.state != "cancel" and m.product_uom_qty > 0
                )

                all_moves_full = bool(active_moves)
                demanded_by_product = {}
                done_by_product = {}
                for move in active_moves:
                    base_uom = move.product_id.uom_id
                    move_demanded_base = move.product_uom._compute_quantity(
                        move.product_uom_qty, base_uom
                    )
                    move_done_base = move.product_uom._compute_quantity(
                        move.quantity, base_uom
                    )
                    if (
                        float_compare(
                            move_done_base,
                            move_demanded_base,
                            precision_rounding=base_uom.rounding,
                        )
                        < 0
                    ):
                        all_moves_full = False
                    demanded_by_product[move.product_id] = (
                        demanded_by_product.get(move.product_id, 0.0)
                        + move_demanded_base
                    )
                    done_by_product[move.product_id] = (
                        done_by_product.get(move.product_id, 0.0) + move_done_base
                    )

                all_products_full = bool(demanded_by_product) and all(
                    float_compare(
                        done_by_product.get(product, 0.0),
                        demanded_qty,
                        precision_rounding=product.uom_id.rounding,
                    )
                    >= 0
                    for product, demanded_qty in demanded_by_product.items()
                )
                is_in_full = (
                    all_moves_full
                    and all_products_full
                    and not picking.backorder_ids
                )
                is_otif = is_in_full and not is_delayed

                picking.wijha_is_delayed = is_delayed
                picking.wijha_is_in_full = is_in_full
                picking.wijha_is_otif = is_otif
                picking.wijha_otif_rate = 100.0 if is_otif else 0.0
                picking.wijha_delay_rate = 100.0 if is_delayed else 0.0
            else:
                picking.wijha_delivery_lead_days = 0.0
                is_late_open = (
                    picking.state not in ("done", "cancel")
                    and bool(target_dt and now > target_dt)
                )
                picking.wijha_is_delayed = is_late_open
                picking.wijha_is_in_full = False
                picking.wijha_is_otif = False
                picking.wijha_otif_rate = 0.0
                picking.wijha_delay_rate = 100.0 if is_late_open else 0.0

    @api.model
    def _cron_update_open_delivery_delays(self):
        """Actualise wijha_is_delayed et wijha_delay_rate sur les livraisons sortantes ouvertes."""
        now = fields.Datetime.now()
        open_pickings = self.search(
            [
                ("picking_type_code", "=", "outgoing"),
                ("state", "not in", ("done", "cancel")),
                "|",
                ("date_deadline", "!=", False),
                ("scheduled_date", "!=", False),
            ]
        )
        to_recompute = self.env["stock.picking"]
        for picking in open_pickings:
            target_dt = picking.date_deadline or picking.scheduled_date
            should_be_delayed = bool(target_dt and now > target_dt)
            expected_rate = 100.0 if should_be_delayed else 0.0
            if (
                picking.wijha_is_delayed != should_be_delayed
                or picking.wijha_delay_rate != expected_rate
            ):
                to_recompute |= picking
        if to_recompute:
            to_recompute._compute_wijha_kpi_metrics()
        return len(to_recompute)

    @api.constrains(
        "wijha_odometer",
        "wijha_arrival_odometer",
        "wijha_departure_datetime",
        "wijha_arrival_datetime",
        "wijha_actual_delivery_datetime",
    )
    def _check_wijha_transport_values(self):
        for picking in self:
            if picking.wijha_odometer < 0 or picking.wijha_arrival_odometer < 0:
                raise ValidationError(_("Le kilométrage ne peut pas être négatif."))
            if picking.wijha_arrival_odometer > 0 and picking.wijha_odometer <= 0:
                raise ValidationError(
                    _(
                        "Veuillez renseigner un kilométrage au départ strictement positif "
                        "avant de saisir le kilométrage à l'arrivée."
                    )
                )
            if (
                picking.wijha_arrival_odometer > 0
                and picking.wijha_arrival_odometer < picking.wijha_odometer
            ):
                raise ValidationError(
                    _("Le kilométrage à l'arrivée doit être supérieur ou égal au kilométrage au départ.")
                )
            if (
                picking.wijha_departure_datetime
                and picking.wijha_arrival_datetime
                and picking.wijha_arrival_datetime < picking.wijha_departure_datetime
            ):
                raise ValidationError(
                    _("La date et l'heure d'arrivée doivent être postérieures au départ.")
                )
            if (
                picking.wijha_departure_datetime
                and picking.wijha_actual_delivery_datetime
                and picking.wijha_actual_delivery_datetime < picking.wijha_departure_datetime
            ):
                raise ValidationError(
                    _("La date réelle de livraison client doit être postérieure au départ.")
                )

    def button_validate(self):
        now = fields.Datetime.now()
        for picking in self:
            if picking.wijha_transport_operation:
                if picking.picking_type_code != "outgoing":
                    raise UserError(
                        _(
                            "L'option « Livraison liée à une prestation de transport WIJHA » "
                            "est réservée aux transferts sortants."
                        )
                    )
                if not picking.wijha_vehicle_registration:
                    raise UserError(_("Veuillez renseigner l'immatriculation du véhicule."))
                if not picking.wijha_driver_name:
                    raise UserError(_("Veuillez renseigner le nom du chauffeur."))
                if picking.wijha_odometer <= 0:
                    raise UserError(
                        _("Veuillez renseigner un kilométrage au départ strictement positif.")
                    )
                if (
                    picking.wijha_arrival_odometer > 0
                    and picking.wijha_arrival_odometer < picking.wijha_odometer
                ):
                    raise UserError(
                        _("Le kilométrage à l'arrivée doit être supérieur ou égal au kilométrage au départ.")
                    )
                if not picking.wijha_departure_datetime:
                    picking.wijha_departure_datetime = now
        return super().button_validate()
