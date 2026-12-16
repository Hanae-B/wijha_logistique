from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    wijha_item_type = fields.Selection(
        [
            ("spare_part", "Pièce de rechange"),
            ("vehicle", "Véhicule"),
            ("transport_service", "Service de transport"),
            ("consumable", "Consommable"),
            ("other", "Autre"),
        ],
        string="Type d'article WIJHA",
        default="spare_part",
        index=True,
    )
    wijha_brand = fields.Char(string="Marque / Constructeur", index=True)
    wijha_manufacturer_ref = fields.Char(
        string="Référence constructeur",
        index=True,
    )
    wijha_compatible_vehicles = fields.Char(
        string="Compatibilité véhicules",
        help="Ex. : Renault Master 2020, Peugeot Boxer 2021.",
    )
    wijha_warranty_months = fields.Integer(string="Garantie (mois)", default=0)
    wijha_is_serial_tracked = fields.Boolean(
        string="Suivi par numéro de série",
        help="À activer pour les véhicules ou les pièces critiques nécessitant une traçabilité individuelle.",
    )
    wijha_min_stock_qty = fields.Float(
        string="Seuil d'alerte stock",
        default=5.0,
        help="Quantité minimale déclenchant une alerte de stock critique ou de réapprovisionnement.",
    )
    wijha_stock_status = fields.Selection(
        [
            ("ok", "Disponible"),
            ("low", "Stock critique"),
            ("out", "Rupture de stock"),
            ("na", "Non suivi / Service"),
        ],
        string="Statut stock WIJHA",
        compute="_compute_wijha_stock_status",
        search="_search_wijha_stock_status",
    )
    wijha_is_alert_active = fields.Boolean(
        string="Alerte stock active",
        compute="_compute_wijha_stock_status",
        search="_search_wijha_is_alert_active",
    )

    @api.depends("type", "is_storable", "qty_available", "wijha_min_stock_qty")
    def _compute_wijha_stock_status(self):
        for product in self:
            if product.type == "service" or not product.is_storable:
                product.wijha_stock_status = "na"
                product.wijha_is_alert_active = False
            elif product.qty_available <= 0:
                product.wijha_stock_status = "out"
                product.wijha_is_alert_active = True
            elif product.qty_available <= product.wijha_min_stock_qty:
                product.wijha_stock_status = "low"
                product.wijha_is_alert_active = True
            else:
                product.wijha_stock_status = "ok"
                product.wijha_is_alert_active = False

    def _search_wijha_stock_status(self, operator, value):
        valid_statuses = {"ok", "low", "out", "na"}
        if operator in ("=", "!="):
            target_values = {value} if isinstance(value, str) else set()
        elif operator in ("in", "not in") and isinstance(value, (list, tuple, set)):
            target_values = set(value)
        else:
            return []

        if operator in ("!=", "not in"):
            target_values = valid_statuses - target_values

        if target_values <= {"ok", "low", "out"}:
            candidates = self.search([("type", "!=", "service"), ("is_storable", "=", True)])
        else:
            candidates = self.search([])

        matching_ids = candidates.filtered(
            lambda p: p.wijha_stock_status in target_values
        ).ids
        return [("id", "in", matching_ids)]

    def _search_wijha_is_alert_active(self, operator, value):
        if operator not in ("=", "!="):
            return []
        want_alert = bool(value) if operator == "=" else not bool(value)
        target = ("low", "out") if want_alert else ("ok", "na")
        return self._search_wijha_stock_status("in", target)

    @api.model
    def _prepare_wijha_serial_sync_vals(self, vals, record=None):
        """Synchronise wijha_item_type, type, is_storable, tracking et wijha_is_serial_tracked."""
        vals = dict(vals)
        item_type = vals.get(
            "wijha_item_type",
            record.wijha_item_type if record else "spare_part",
        )
        p_type = vals.get(
            "type",
            record.type if record else ("service" if item_type == "transport_service" else "consu"),
        )
        serial_in = "wijha_is_serial_tracked" in vals
        tracking_in = "tracking" in vals

        if item_type == "transport_service":
            if serial_in and vals["wijha_is_serial_tracked"]:
                raise ValidationError(
                    _("Un service de transport ne peut pas être suivi par numéro de série.")
                )
            if tracking_in and vals["tracking"] != "none":
                raise ValidationError(
                    _("Un service de transport ne peut pas avoir de traçabilité par lot ou série.")
                )
            vals["type"] = "service"
            vals["is_storable"] = False
            vals["wijha_is_serial_tracked"] = False
            vals["tracking"] = "none"
            return vals

        if "wijha_item_type" in vals and item_type in ("spare_part", "vehicle", "consumable"):
            if "type" not in vals:
                vals["type"] = "consu"
            if "is_storable" not in vals:
                vals["is_storable"] = True
            p_type = vals["type"]

        if p_type == "service" or ("is_storable" in vals and not vals["is_storable"]):
            if (serial_in and vals["wijha_is_serial_tracked"]) or (
                tracking_in and vals["tracking"] == "serial"
            ):
                raise ValidationError(
                    _("Un article de type service ou non stockable ne peut pas être suivi par numéro de série.")
                )
            vals["wijha_is_serial_tracked"] = False
            vals["tracking"] = "none"
            return vals

        if serial_in and tracking_in:
            if vals["wijha_is_serial_tracked"] and vals["tracking"] != "serial":
                raise ValidationError(
                    _("Incohérence : le suivi par numéro de série WIJHA exige tracking='serial'.")
                )
            if not vals["wijha_is_serial_tracked"] and vals["tracking"] == "serial":
                raise ValidationError(
                    _("Incohérence : tracking='serial' exige d'activer le suivi par numéro de série WIJHA.")
                )

        if serial_in:
            if vals["wijha_is_serial_tracked"]:
                vals["type"] = "consu"
                vals["is_storable"] = True
                vals["tracking"] = "serial"
            else:
                current_tracking = record.tracking if record else "none"
                if not tracking_in and current_tracking == "serial":
                    vals["tracking"] = "none"
        elif tracking_in:
            if vals["tracking"] == "serial":
                vals["type"] = "consu"
                vals["is_storable"] = True
                vals["wijha_is_serial_tracked"] = True
            else:
                vals["wijha_is_serial_tracked"] = False
        elif record and record.is_storable and record.type != "service":
            # Préserve la cohérence si un champ existant était déjà en serial
            if record.tracking == "serial" and not record.wijha_is_serial_tracked:
                vals["wijha_is_serial_tracked"] = True
            elif record.wijha_is_serial_tracked and record.tracking != "serial":
                vals["tracking"] = "serial"

        return vals

    @api.model_create_multi
    def create(self, vals_list):
        normalized = [self._prepare_wijha_serial_sync_vals(vals) for vals in vals_list]
        return super().create(normalized)

    def write(self, vals):
        if self.env.context.get("wijha_skip_serial_sync"):
            return super().write(vals)

        sync_keys = {"wijha_item_type", "wijha_is_serial_tracked", "tracking", "type", "is_storable"}
        if not (sync_keys & set(vals.keys())) or len(self) <= 1:
            normalized = self._prepare_wijha_serial_sync_vals(
                vals, record=self[:1] if len(self) == 1 else None
            )
            return super(
                ProductTemplate, self.with_context(wijha_skip_serial_sync=True)
            ).write(normalized)

        res = True
        for product in self:
            normalized = product._prepare_wijha_serial_sync_vals(vals, record=product)
            res = (
                super(
                    ProductTemplate, product.with_context(wijha_skip_serial_sync=True)
                ).write(normalized)
                and res
            )
        return res

    @api.onchange("wijha_item_type", "wijha_is_serial_tracked", "tracking", "type", "is_storable")
    def _onchange_wijha_item_type(self):
        for product in self:
            if product.wijha_item_type == "transport_service":
                product.type = "service"
                product.is_storable = False
                product.wijha_is_serial_tracked = False
                product.tracking = "none"
            elif product.type == "service" or not product.is_storable:
                if product.wijha_is_serial_tracked and product.wijha_item_type in (
                    "spare_part",
                    "vehicle",
                    "consumable",
                ):
                    product.type = "consu"
                    product.is_storable = True
                    product.tracking = "serial"
                else:
                    product.wijha_is_serial_tracked = False
                    product.tracking = "none"
            else:
                if product.wijha_item_type in ("spare_part", "vehicle", "consumable"):
                    product.type = "consu"
                    product.is_storable = True
                if product.wijha_is_serial_tracked:
                    product.tracking = "serial"
                elif product.tracking == "serial":
                    product.wijha_is_serial_tracked = True

    @api.constrains(
        "wijha_item_type",
        "type",
        "is_storable",
        "tracking",
        "wijha_is_serial_tracked",
        "wijha_warranty_months",
        "wijha_min_stock_qty",
    )
    def _check_wijha_product_rules(self):
        for product in self:
            if product.wijha_item_type == "transport_service" and product.type != "service":
                raise ValidationError(
                    _("Un article classé « Service de transport » doit avoir le type Service.")
                )
            if product.wijha_is_serial_tracked and (
                product.type == "service" or not product.is_storable or product.tracking != "serial"
            ):
                raise ValidationError(
                    _(
                        "Le suivi par numéro de série WIJHA nécessite un article stockable "
                        "avec une traçabilité par numéro de série (tracking='serial')."
                    )
                )
            if not product.wijha_is_serial_tracked and product.tracking == "serial":
                raise ValidationError(
                    _(
                        "La traçabilité par numéro de série (tracking='serial') doit être "
                        "synchronisée avec le suivi par numéro de série WIJHA."
                    )
                )
            if product.wijha_warranty_months < 0:
                raise ValidationError(
                    _("La durée de garantie ne peut pas être négative.")
                )
            if product.wijha_min_stock_qty < 0:
                raise ValidationError(
                    _("Le seuil d'alerte stock ne peut pas être négatif.")
                )

    def action_create_stock_alert_activity(self):
        """Crée ou met à jour une unique activité de réapprovisionnement ouverte par article en alerte."""
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        for product in self.filtered("wijha_is_alert_active"):
            user = product.responsible_id or self.env.user
            status_label = (
                _("RUPTURE DE STOCK")
                if product.wijha_stock_status == "out"
                else _("STOCK CRITIQUE")
            )
            summary = _("Réapprovisionnement WIJHA : %s", status_label)
            note = _(
                "Alerte %(status)s sur %(name)s : disponible %(qty).2f (seuil %(min_qty).2f).",
                status=status_label,
                name=product.display_name,
                qty=product.qty_available,
                min_qty=product.wijha_min_stock_qty,
            )
            if todo_type:
                existing_activity = product.activity_ids.filtered(
                    lambda a: a.activity_type_id == todo_type
                    and a.summary
                    and "WIJHA" in a.summary
                )[:1]
                if existing_activity:
                    existing_activity.write(
                        {
                            "summary": summary,
                            "note": note,
                            "user_id": user.id,
                        }
                    )
                else:
                    product.activity_schedule(
                        activity_type_id=todo_type.id,
                        summary=summary,
                        note=note,
                        user_id=user.id,
                    )
            else:
                product.message_post(body=note)
        return True
