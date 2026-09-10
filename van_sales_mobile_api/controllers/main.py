import odoo
from odoo import http, fields
from odoo.http import request
from datetime import datetime
import logging

_logger = logging.getLogger(__name__)

class VanSalesMobileAPI(http.Controller):

    # Made db parameter optional (defaulting to None) and accepted kwargs for forward compatibility
    @http.route('/api/van_sales/login', type='json', auth='none', methods=['POST'], csrf=False)
    def mobile_login(self, login, password, db=None, **kw):
        try:
            # If db is not passed, resolve it automatically from request or config
            if not db:
                db = request.db or odoo.tools.config.get('db_name')
            # Fallback to listing database options if still unresolved
            if not db:
                import odoo.service.db
                try:
                    dbs = odoo.service.db.list_dbs()
                    if len(dbs) == 1:
                        db = dbs[0]
                    elif 'tersgoodstest' in dbs:
                        db = 'tersgoodstest'
                    elif dbs:
                        db = dbs[0]
                except Exception:
                    pass
            
            if not db:
                return {'success': False, 'error': 'Database could not be resolved'}
            
            request.future_response.set_cookie('db', db)

            credential = {'login': login, 'password': password, 'type': 'password'}
            request.session.authenticate(db, credential)
            uid = request.session.uid
            
            if not uid:
                return {'success': False, 'error': 'Invalid Database, Username, or Password'}

            user = request.env['res.users'].sudo().browse(uid)
            company = user.company_id

            # Return company name and currency code at both root and config levels
            return {
                'success': True,
                'session_id': request.session.sid,
                'user': {'uid': user.id, 'name': user.name},
                'company_name': company.name,
                'main_currency': company.currency_id.name,
                'config': {
                    'company_name': company.name,
                    'currency_id': company.currency_id.id,
                    'currency_name': company.currency_id.name,
                    'currency_symbol': company.currency_id.symbol,
                }
            }
        except Exception as e:
            request.env.cr.rollback()
            return {'success': False, 'error': f'Authentication failed: {str(e)}'}

    @http.route('/api/van_sales/sync/customers', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_customers(self, last_sync_date=False):
        try:
            domain = ['|', ('is_company', '=', True), ('customer_rank', '>', 0)]
            if last_sync_date and isinstance(last_sync_date, str):
                domain.append(('write_date', '>=', last_sync_date))
                
            customers = request.env['res.partner'].search_read(
                domain, 
                ['id', 'name', 'phone', 'email', 'street', 'city', 'property_product_pricelist', 'write_date']
            )
            
            for cust in customers:
                if cust.get('property_product_pricelist'):
                    cust['pricelist_id'] = cust['property_product_pricelist'][0]
                    del cust['property_product_pricelist']
                else:
                    cust['pricelist_id'] = False
            
            return {'success': True, 'count': len(customers), 'data': customers}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @http.route('/api/van_sales/sync/products', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_products(self, last_sync_date=False):
        try:
            domain = [('sale_ok', '=', True)]
            if last_sync_date and isinstance(last_sync_date, str):
                domain.append(('write_date', '>=', last_sync_date))
                
            products = request.env['product.product'].search_read(
                domain, 
                ['id', 'name', 'default_code', 'lst_price', 'taxes_id', 'categ_id', 'write_date']
            )
            
            categories = request.env['product.category'].search_read([], ['id', 'name'])
            pricelists = request.env['product.pricelist'].search([])
            
            for product in products:
                if product['categ_id']:
                    product['category_id'] = product['categ_id'][0]
                    product['category_name'] = product['categ_id'][1]
                product['image_url'] = f"/web/image?model=product.product&id={product['id']}&field=image_512"
                
                product_record = request.env['product.product'].browse(product['id'])
                product['pricelist_prices'] = {str(pl.id): pl._get_product_price(product_record, 1.0) for pl in pricelists}
            
            return {'success': True, 'categories': categories, 'data': products}
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    @http.route('/api/van_sales/sync/stock', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_stock(self, location_id=False):
        try:
            domain = [('location_id.usage', '=', 'internal'), ('quantity', '>', 0)]
            if location_id:
                domain = [('location_id', '=', int(location_id)), ('quantity', '>', 0)]
                
            quants = request.env['stock.quant'].search(domain)
            stock_dict = {}
            for quant in quants:
                pid = quant.product_id.id
                stock_dict[pid] = stock_dict.get(pid, 0.0) + (quant.quantity - quant.reserved_quantity)
                
            return {
                'success': True,
                'data': [{'product_id': pid, 'qty_available': qty} for pid, qty in stock_dict.items() if qty > 0]
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    @http.route('/api/van_sales/sync/invoices', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_invoices(self, last_sync_date=False):
        try:
            domain = [('move_type', '=', 'out_invoice'), ('state', '=', 'posted')]
            if last_sync_date and isinstance(last_sync_date, str):
                domain.append(('write_date', '>=', last_sync_date))
                
            invoices = request.env['account.move'].search_read(
                domain, ['id', 'name', 'partner_id', 'invoice_date', 'amount_total', 'amount_residual', 'payment_state']
            )
            
            for inv in invoices:
                sale_order = request.env['sale.order'].search([('invoice_ids', 'in', [inv['id']])], limit=1)
                inv['client_order_ref'] = sale_order.client_order_ref if sale_order and sale_order.client_order_ref else None

                lines = request.env['account.move.line'].search_read(
                    [('move_id', '=', inv['id']), ('display_type', '=', 'product')],
                    ['product_id', 'quantity', 'price_unit', 'price_subtotal']
                )
                for line in lines:
                    if isinstance(line.get('product_id'), (list, tuple)):
                        line['product_name'] = line['product_id'][1]
                        line['product_id'] = line['product_id'][0]
                inv['lines'] = lines
                
            return {'success': True, 'count': len(invoices), 'data': invoices}
        except Exception as e:
            _logger.error(f"Sync Invoices Error: {str(e)}")
            return {'success': False, 'error': str(e)}

    @http.route('/api/van_sales/sync/orders', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_orders(self, orders=None):
        if not orders:
            return {'success': True, 'processed': 0, 'results': []}

        results = []
        processed_count = 0
        
        for mobile_order in orders:
            uuid = mobile_order.get('mobile_uuid')
            payload = mobile_order.get('payload', {})
            
            try:
                with request.env.cr.savepoint():
                    if uuid and request.env['sale.order'].search([('client_order_ref', '=', uuid)], limit=1):
                        results.append({'mobile_uuid': uuid, 'status': 'skipped', 'message': 'Order already exists'})
                        continue

                    partner_id = int(payload.get('partner_id', 0))
                    pay_now = bool(payload.get('pay_now', False))
                    lines = [{
                        'product_id': int(l.get('product_id')),
                        'qty': float(l.get('qty', 0)),
                        'price': float(l.get('price_unit', 0))
                    } for l in payload.get('lines', []) if int(l.get('product_id', 0)) > 0]

                    # Call the Business Logic Model
                    result = request.env['van.sales.api'].checkout_cart(partner_id, lines, pay_now)
                    
                    if result.get('success'):
                        sale_order = request.env['sale.order'].browse(result['sale_order_id'])
                        sale_order.write({'client_order_ref': uuid})
                        results.append({'mobile_uuid': uuid, 'status': 'success', 'sale_order_id': result['sale_order_id']})
                        processed_count += 1
                    else:
                        results.append({'mobile_uuid': uuid, 'status': 'error', 'message': result.get('error')})

            except Exception as e:
                results.append({'mobile_uuid': uuid, 'status': 'error', 'message': str(e)})

        return {'success': True, 'processed': processed_count, 'results': results}

    @http.route('/api/van_sales/sync/payments', type='json', auth='user', methods=['POST'], csrf=False)
    def sync_payments(self, payments=None):
        if not payments:
            return {'success': True, 'processed': 0, 'results': []}

        _logger.info(f"Incoming Payments Batch: {payments}")
        results = []
        
        for pay in payments:
            try:
                with request.env.cr.savepoint():
                    uuid = pay.get('mobile_uuid')
                    if uuid:
                        existing = request.env['account.payment'].search([('memo', '=', f"Mobile Cash Payment: {uuid}")], limit=1)
                        if existing:
                            results.append({'mobile_uuid': uuid, 'status': 'success'})
                            continue

                    raw_amount = pay.get('amount') or pay.get('amount_paid')
                    total_amount = float(raw_amount or 0.0)
                    if total_amount <= 0: continue

                    partner_id = pay.get('partner_id')
                    if not partner_id and pay.get('invoice_id'):
                        target_invoice = request.env['account.move'].browse(int(pay.get('invoice_id')))
                        partner_id = target_invoice.partner_id.id

                    payment = request.env['account.payment'].create({
                        'payment_type': 'inbound',
                        'partner_type': 'customer',
                        'partner_id': int(partner_id),
                        'amount': total_amount,
                        'date': fields.Date.today(),
                        'journal_id': request.env['account.journal'].search([('type', '=', 'cash')], limit=1).id,
                        'memo': f"Mobile Cash Payment: {uuid}",
                    })
                    payment.action_post()

                    payment_receivable_line = payment.move_id.line_ids.filtered(
                        lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled
                    )

                    for alloc in pay.get('allocation_json', []):
                        alloc_amount = float(alloc.get('amount') or alloc.get('amount_applied') or 0.0)
                        if alloc_amount <= 0: continue

                        invoice = request.env['account.move'].browse(int(alloc['invoice_id']))
                        if invoice and invoice.state == 'posted':
                            invoice_receivable_line = invoice.line_ids.filtered(
                                lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled
                            )
                            if payment_receivable_line and invoice_receivable_line:
                                (payment_receivable_line + invoice_receivable_line).reconcile()

                    results.append({'mobile_uuid': pay.get('mobile_uuid'), 'status': 'success'})
            except Exception as e:
                _logger.error(f"Payment Sync Error for {pay.get('mobile_uuid')}: {str(e)}")
                results.append({'mobile_uuid': pay.get('mobile_uuid'), 'status': 'error', 'message': str(e)})

        return {'success': True, 'results': results}