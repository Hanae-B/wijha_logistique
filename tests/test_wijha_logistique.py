from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestWijhaLogistique(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.uom_unit = cls.env.ref("uom.product_uom_unit")
        cls.uom_pack_10 = cls.env["uom.uom"].create(
            {
                "name": "Boîte de 10 WIJHA",
                "relative_uom_id": cls.uom_unit.id,
                "relative_factor": 10.0,
                "rounding": 0.01,
            }
        )

        cls.customer = cls.env["res.partner"].create({"name": "Client WIJHA Test"})
        cls.vendor = cls.env["res.partner"].create({"name": "Fournisseur WIJHA Test"})

        cls.warehouse_main = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.warehouse_alt = cls.env["stock.warehouse"].create(
            {
                "name": "Entrepôt Secondaire WIJHA",
                "code": "WJ2",
                "company_id": cls.company.id,
            }
        )

        cls.product_a = cls.env["product.product"].create(
            {
                "name": "Filtre à huile WIJHA",
                "type": "consu",
                "is_storable": True,
                "uom_id": cls.uom_unit.id,
                "wijha_item_type": "spare_part",
                "wijha_min_stock_qty": 5.0,
            }
        )
        cls.product_b = cls.env["product.product"].create(
            {
                "name": "Plaquette frein WIJHA",
                "type": "consu",
                "is_storable": True,
                "uom_id": cls.uom_unit.id,
                "wijha_item_type": "spare_part",
                "wijha_min_stock_qty": 5.0,
            }
        )

    def _set_stock(self, product, warehouse, qty):
        self.env["stock.quant"]._update_available_quantity(
            product, warehouse.lot_stock_id, qty
        )

    def _validate_picking_with_backorder_choice(self, picking, create_backorder=True):
        res = picking.button_validate()
        if isinstance(res, dict) and res.get("res_model") == "stock.backorder.confirmation":
            wiz = Form(
                self.env["stock.backorder.confirmation"].with_context(**res["context"])
            ).save()
            if create_backorder:
                wiz.process()
            else:
                wiz.process_cancel_backorder()

    def test_01_serial_tracking_sync_create_write_import_onchange(self):
        """Cohérence bidirectionnelle du suivi par numéro de série en création, écriture, import et onchange."""
        tmpl = self.env["product.template"].create(
            {
                "name": "Alternateur WIJHA",
                "wijha_item_type": "spare_part",
                "wijha_is_serial_tracked": True,
            }
        )
        self.assertEqual(tmpl.tracking, "serial")
        self.assertTrue(tmpl.is_storable)
        self.assertEqual(tmpl.type, "consu")

        tmpl.write({"wijha_is_serial_tracked": False})
        self.assertEqual(tmpl.tracking, "none")

        tmpl.write({"tracking": "serial"})
        self.assertTrue(tmpl.wijha_is_serial_tracked)

        load_res = self.env["product.template"].load(
            ["name", "wijha_item_type", "wijha_is_serial_tracked"],
            [["Injecteur Importé WIJHA", "spare_part", "True"]],
        )
        self.assertFalse(load_res["messages"])
        imported = self.env["product.template"].browse(load_res["ids"])
        self.assertEqual(imported.tracking, "serial")
        self.assertTrue(imported.is_storable)

        with Form(self.env["product.template"]) as form:
            form.name = "Transport Formulaire"
            form.wijha_item_type = "spare_part"
            form.wijha_is_serial_tracked = True
            self.assertEqual(form.tracking, "serial")
            form.wijha_item_type = "transport_service"
            self.assertEqual(form.type, "service")
            self.assertFalse(form.wijha_is_serial_tracked)
            self.assertEqual(form.tracking, "none")

        with self.assertRaises(ValidationError):
            self.env["product.template"].create(
                {
                    "name": "Service Incohérent",
                    "wijha_item_type": "transport_service",
                    "wijha_is_serial_tracked": True,
                }
            )

    def test_02_no_duplicate_replenishment_activity(self):
        """Empêche la duplication des activités de réapprovisionnement ouvertes."""
        tmpl = self.product_a.product_tmpl_id
        self.assertTrue(tmpl.wijha_is_alert_active)

        tmpl.action_create_stock_alert_activity()
        tmpl.action_create_stock_alert_activity()

        todo_type = self.env.ref("mail.mail_activity_data_todo")
        activities = tmpl.activity_ids.filtered(
            lambda a: a.activity_type_id == todo_type and a.summary and "WIJHA" in a.summary
        )
        self.assertEqual(len(activities), 1)

    def test_03_sale_shortage_grouped_by_product_and_warehouse(self):
        """Détection des ruptures regroupée par produit (avec UoM) et isolée par entrepôt."""
        self._set_stock(self.product_a, self.warehouse_main, 8.0)
        self._set_stock(self.product_a, self.warehouse_alt, 20.0)

        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse_main.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product_a.id,
                            "product_uom_qty": 5.0,
                            "product_uom_id": self.uom_unit.id,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "product_id": self.product_a.id,
                            "product_uom_qty": 5.0,
                            "product_uom_id": self.uom_unit.id,
                        },
                    ),
                ],
            }
        )
        # 5 + 5 = 10 > 8 disponibles sur warehouse_main (même si warehouse_alt a 20)
        self.assertTrue(order.wijha_has_stock_shortage)

        # Bascule vers l'entrepôt secondaire ayant 20 unités -> plus de rupture
        order.warehouse_id = self.warehouse_alt
        order.invalidate_recordset(["wijha_has_stock_shortage"])
        self.assertFalse(order.wijha_has_stock_shortage)

    def test_04_in_full_no_compensation_and_uom_handling(self):
        """Le calcul In-Full interdit la compensation entre articles et gère les UoM."""
        self._set_stock(self.product_a, self.warehouse_main, 50.0)
        self._set_stock(self.product_b, self.warehouse_main, 50.0)

        now = fields.Datetime.now()
        picking = self.env["stock.picking"].create(
            {
                "partner_id": self.customer.id,
                "picking_type_id": self.warehouse_main.out_type_id.id,
                "location_id": self.warehouse_main.lot_stock_id.id,
                "location_dest_id": self.customer.property_stock_customer.id,
                "scheduled_date": now + timedelta(days=2),
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "name": self.product_a.name,
                            "product_id": self.product_a.id,
                            "product_uom_qty": 1.0,
                            "product_uom": self.uom_pack_10.id,  # 10 unités
                            "location_id": self.warehouse_main.lot_stock_id.id,
                            "location_dest_id": self.customer.property_stock_customer.id,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "name": self.product_b.name,
                            "product_id": self.product_b.id,
                            "product_uom_qty": 5.0,
                            "product_uom": self.uom_unit.id,
                            "location_id": self.warehouse_main.lot_stock_id.id,
                            "location_dest_id": self.customer.property_stock_customer.id,
                        },
                    ),
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        # Sur-livraison sur produit A (2 boîtes = 20 unités) mais sous-livraison sur produit B (3/5)
        move_a = picking.move_ids.filtered(lambda m: m.product_id == self.product_a)
        move_b = picking.move_ids.filtered(lambda m: m.product_id == self.product_b)
        move_a.quantity = 2.0
        move_b.quantity = 3.0
        self._validate_picking_with_backorder_choice(picking, create_backorder=False)

        self.assertEqual(picking.state, "done")
        self.assertFalse(picking.wijha_is_in_full)
        self.assertFalse(picking.wijha_is_otif)

    def test_05_actual_delivery_date_and_partial_sale_on_time(self):
        """Distingue date de validation et date réelle client, et corrige le statut à temps partiel."""
        self._set_stock(self.product_a, self.warehouse_main, 20.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse_main.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product_a.id,
                            "product_uom_qty": 10.0,
                            "product_uom_id": self.uom_unit.id,
                        },
                    )
                ],
            }
        )
        order.action_confirm()
        picking_1 = order.picking_ids
        deadline = order.date_order + timedelta(days=1)
        picking_1.write({"date_deadline": deadline, "scheduled_date": deadline})

        # Livraison partielle de 6/10 -> génère un reliquat ouvert
        picking_1.move_ids.quantity = 6.0
        self._validate_picking_with_backorder_choice(picking_1, create_backorder=True)

        # Le 1er BL est livré à temps mais la commande reste partielle -> pas livrée à temps
        self.assertTrue(picking_1.wijha_is_otif is False)
        self.assertFalse(order.wijha_on_time_delivery)

        # Livraison du reliquat avec date réelle client postérieure à l'échéance (même si date_done est à temps)
        backorder = order.picking_ids.filtered(lambda p: p.id != picking_1.id)
        backorder.write(
            {
                "date_deadline": deadline,
                "wijha_actual_delivery_datetime": deadline + timedelta(days=2),
            }
        )
        backorder.action_assign()
        backorder.move_ids.quantity = 4.0
        backorder.button_validate()

        self.assertTrue(backorder.wijha_is_in_full)
        self.assertTrue(backorder.wijha_is_delayed)
        self.assertFalse(backorder.wijha_is_otif)
        self.assertFalse(order.wijha_on_time_delivery)
        self.assertGreater(order.wijha_avg_delivery_days, 0.0)

    def test_06_cron_updates_open_delivery_delays(self):
        """L'action planifiée actualise les retards sur les livraisons ouvertes."""
        self._set_stock(self.product_a, self.warehouse_main, 10.0)
        past_dt = fields.Datetime.now() - timedelta(hours=3)
        picking = self.env["stock.picking"].create(
            {
                "partner_id": self.customer.id,
                "picking_type_id": self.warehouse_main.out_type_id.id,
                "location_id": self.warehouse_main.lot_stock_id.id,
                "location_dest_id": self.customer.property_stock_customer.id,
                "scheduled_date": fields.Datetime.now() + timedelta(days=1),
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "name": self.product_a.name,
                            "product_id": self.product_a.id,
                            "product_uom_qty": 2.0,
                            "product_uom": self.uom_unit.id,
                            "location_id": self.warehouse_main.lot_stock_id.id,
                            "location_dest_id": self.customer.property_stock_customer.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        self.assertFalse(picking.wijha_is_delayed)

        # Simule le passage du temps via SQL sur date_deadline sans déclencher de write ORM
        self.env.cr.execute(
            "UPDATE stock_picking SET date_deadline = %s WHERE id = %s",
            (past_dt, picking.id),
        )
        picking.invalidate_recordset(["date_deadline"])
        self.env["stock.picking"]._cron_update_open_delivery_delays()
        self.assertTrue(picking.wijha_is_delayed)
        self.assertEqual(picking.wijha_delay_rate, 100.0)

    def test_07_purchase_unreceived_excluded_from_supplier_avg(self):
        """Les achats non réceptionnés sont exclus des moyennes de performance fournisseur."""
        now = fields.Datetime.now()
        po_open = self.env["purchase.order"].create(
            {
                "partner_id": self.vendor.id,
                "date_planned": now,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product_a.id,
                            "product_qty": 5.0,
                            "price_unit": 10.0,
                        },
                    )
                ],
            }
        )
        po_open.button_confirm()
        self.assertFalse(po_open.wijha_is_received)

        po_done = self.env["purchase.order"].create(
            {
                "partner_id": self.vendor.id,
                "date_planned": now - timedelta(days=4),
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product_a.id,
                            "product_qty": 5.0,
                            "price_unit": 10.0,
                        },
                    )
                ],
            }
        )
        po_done.button_confirm()
        receipt = po_done.picking_ids
        receipt.move_ids.quantity = 5.0
        receipt.button_validate()
        self.assertTrue(po_done.wijha_is_received)
        self.assertAlmostEqual(po_done.wijha_supplier_delay_days, 4.0, delta=0.1)

        groups = self.env["purchase.order"]._read_group(
            [("partner_id", "=", self.vendor.id)],
            groupby=["partner_id"],
            aggregates=["__count", "wijha_supplier_delay_days:avg"],
        )
        self.assertEqual(len(groups), 1)
        _partner, count, avg_delay = groups[0]
        self.assertEqual(count, 2)
        # La moyenne doit être ~4.0 (uniquement po_done) et non ~2.0
        self.assertAlmostEqual(avg_delay, 4.0, delta=0.1)

    def test_08_mileage_validation_rules(self):
        """Vérifie les règles de validation du kilométrage et le calcul de distance."""
        self._set_stock(self.product_a, self.warehouse_main, 10.0)
        picking = self.env["stock.picking"].create(
            {
                "partner_id": self.customer.id,
                "picking_type_id": self.warehouse_main.out_type_id.id,
                "location_id": self.warehouse_main.lot_stock_id.id,
                "location_dest_id": self.customer.property_stock_customer.id,
                "wijha_transport_operation": True,
                "wijha_vehicle_registration": "12345-A-1",
                "wijha_driver_name": "Karim",
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "name": self.product_a.name,
                            "product_id": self.product_a.id,
                            "product_uom_qty": 1.0,
                            "product_uom": self.uom_unit.id,
                            "location_id": self.warehouse_main.lot_stock_id.id,
                            "location_dest_id": self.customer.property_stock_customer.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.action_assign()
        picking.move_ids.quantity = 1.0

        # Kilométrage départ à 0 bloqué à la validation
        with self.assertRaises(UserError):
            picking.button_validate()

        # Kilométrage arrivée sans départ > 0 bloqué
        with self.assertRaises(ValidationError):
            picking.write({"wijha_arrival_odometer": 1500.0})

        # Kilométrage négatif bloqué
        with self.assertRaises(ValidationError):
            picking.write({"wijha_odometer": -10.0})

        # Kilométrage arrivée < départ bloqué
        picking.write({"wijha_odometer": 1000.0})
        with self.assertRaises(ValidationError):
            picking.write({"wijha_arrival_odometer": 950.0})

        # Cas valide
        picking.write({"wijha_arrival_odometer": 1125.5})
        self.assertEqual(picking.wijha_distance_km, 125.5)
        picking.button_validate()
        self.assertEqual(picking.state, "done")
