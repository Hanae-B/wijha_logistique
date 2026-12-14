from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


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
        help="Délai en jours entre la commande (ou création du transfert) et la validation.",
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

    @api.depends(
        "wijha_odometer",
        "wijha_arrival_odometer",
        "wijha_departure_datetime",
        "wijha_arrival_datetime",
    )
    def _compute_wijha_transport_metrics(self):
        for picking in self:
            if (
                picking.wijha_arrival_odometer > 0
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
        "date_deadline",
        "scheduled_date",
        "create_date",
        "sale_id.date_order",
        "backorder_ids",
        "move_ids.product_uom_qty",
        "move_ids.quantity",
        "move_ids.state",
    )
    def _compute_wijha_kpi_metrics(self):
        now = fields.Datetime.now()
        for picking in self:
            target_dt = picking.date_deadline or picking.scheduled_date
            if picking.state == "done" and picking.date_done:
                start_dt = picking.sale_id.date_order or picking.create_date
                if start_dt:
                    lead_days = max(
                        (picking.date_done - start_dt).total_seconds() / 86400.0, 0.0
                    )
                    picking.wijha_delivery_lead_days = round(lead_days, 2)
                else:
                    picking.wijha_delivery_lead_days = 0.0

                is_delayed = bool(target_dt and picking.date_done > target_dt)
                active_moves = picking.move_ids.filtered(lambda m: m.state != "cancel")
                total_demanded = sum(active_moves.mapped("product_uom_qty"))
                total_done = sum(active_moves.mapped("quantity"))
                is_in_full = (
                    bool(active_moves)
                    and total_done >= total_demanded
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

    @api.constrains(
        "wijha_odometer",
        "wijha_arrival_odometer",
        "wijha_departure_datetime",
        "wijha_arrival_datetime",
    )
    def _check_wijha_transport_values(self):
        for picking in self:
            if picking.wijha_odometer < 0 or picking.wijha_arrival_odometer < 0:
                raise ValidationError(_("Le kilométrage ne peut pas être négatif."))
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
                if picking.wijha_odometer < 0:
                    raise UserError(_("Le kilométrage ne peut pas être négatif."))
                if not picking.wijha_departure_datetime:
                    picking.wijha_departure_datetime = now
        return super().button_validate()
