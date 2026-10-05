from odoo.tests import TransactionCase

class TestQuickPurchaseTaxes(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Test Vendor',
            'supplier_rank': 1,
        })

        tax_group = cls.env['account.tax.group'].search([('company_id', '=', cls.env.company.id)], limit=1)
        if not tax_group:
            tax_group = cls.env['account.tax.group'].create({
                'name': 'Test Tax Group',
                'company_id': cls.env.company.id,
            })

        country_id = cls.env.company.account_fiscal_country_id.id or cls.env.company.country_id.id or cls.env['res.country'].search([], limit=1).id

        cls.tax_15 = cls.env['account.tax'].create({
            'name': '15% Purchase Tax',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'tax_group_id': tax_group.id,
            'country_id': country_id,
        })

        cls.tax_0 = cls.env['account.tax'].create({
            'name': '0% Purchase Tax',
            'amount': 0.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'tax_group_id': tax_group.id,
            'country_id': country_id,
        })

        cls.fiscal_position = cls.env['account.fiscal.position'].create({
            'name': 'Tax Exempt FP',
            'tax_ids': [(0, 0, {
                'tax_src_id': cls.tax_15.id,
                'tax_dest_id': cls.tax_0.id,
            })]
        })

        cls.product = cls.env['product.product'].create({
            'name': 'Test Product Taxed',
            'standard_price': 100.0,
            'supplier_taxes_id': [(6, 0, [cls.tax_15.id])],
        })

        cls.journal = cls.env['account.journal'].search([
            ('type', 'in', ('bank', 'cash')),
            ('company_id', '=', cls.env.company.id)
        ], limit=1)

    def test_01_product_direct_tax(self):
        """Test direct product taxes applied on quick purchase lines."""
        qp = self.env['quick.purchase'].create({
            'vendor_id': self.vendor.id,
            'journal_id': self.journal.id,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 2.0,
                'price_unit': 100.0,
                'product_uom_id': self.product.uom_id.id,
            })]
        })

        line = qp.line_ids[0]
        self.assertIn(self.tax_15, line.taxes_id)
        self.assertEqual(line.price_subtotal, 200.0)
        self.assertEqual(line.price_tax, 30.0)
        self.assertEqual(line.price_total, 230.0)

        self.assertEqual(qp.amount_untaxed, 200.0)
        self.assertEqual(qp.amount_tax, 30.0)
        self.assertEqual(qp.amount_total, 230.0)

    def test_02_fiscal_position_tax_mapping(self):
        """Test fiscal position mapping applied on quick purchase lines."""
        qp = self.env['quick.purchase'].create({
            'vendor_id': self.vendor.id,
            'fiscal_position_id': self.fiscal_position.id,
            'journal_id': self.journal.id,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 2.0,
                'price_unit': 100.0,
                'product_uom_id': self.product.uom_id.id,
            })]
        })

        line = qp.line_ids[0]
        self.assertIn(self.tax_0, line.taxes_id)
        self.assertNotIn(self.tax_15, line.taxes_id)
        self.assertEqual(line.price_subtotal, 200.0)
        self.assertEqual(line.price_tax, 0.0)
        self.assertEqual(line.price_total, 200.0)

        self.assertEqual(qp.amount_untaxed, 200.0)
        self.assertEqual(qp.amount_tax, 0.0)
        self.assertEqual(qp.amount_total, 200.0)

    def test_03_is_untaxed_option(self):
        """Test setting quick purchase as untaxed removes taxes."""
        qp = self.env['quick.purchase'].create({
            'vendor_id': self.vendor.id,
            'journal_id': self.journal.id,
            'is_untaxed': True,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 2.0,
                'price_unit': 100.0,
                'product_uom_id': self.product.uom_id.id,
            })]
        })

        line = qp.line_ids[0]
        self.assertEqual(len(line.taxes_id), 0)
        self.assertEqual(line.price_subtotal, 200.0)
        self.assertEqual(line.price_tax, 0.0)
        self.assertEqual(line.price_total, 200.0)

        self.assertEqual(qp.amount_untaxed, 200.0)
        self.assertEqual(qp.amount_tax, 0.0)
        self.assertEqual(qp.amount_total, 200.0)

        # Toggle is_untaxed to False
        qp.write({'is_untaxed': False})
        qp.line_ids._compute_taxes_id()
        self.assertIn(self.tax_15, line.taxes_id)
        self.assertEqual(qp.amount_tax, 30.0)
        self.assertEqual(qp.amount_total, 230.0)
