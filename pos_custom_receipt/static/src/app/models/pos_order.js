import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {
    add_paymentline(payment_method) {
        const isCounter = this.config.show_lbp_dual_currency && this.config.pos?.isCounterCurrencyPaymentMethod(payment_method);
        const due_amount = this.get_due();
        const newPaymentline = super.add_paymentline(...arguments);
        if (newPaymentline && this.config.show_lbp_dual_currency) {
            newPaymentline.update({ is_lbp: !!isCounter });
            if (isCounter && this.config.pos && due_amount > 0) {
                const pos = this.config.pos;
                const rate = pos.getExchangeRate();
                const amount_to_set = parseFloat((due_amount / rate).toFixed(2));
                newPaymentline.amount_paid_native = amount_to_set;
                newPaymentline.set_amount(pos.toBaseAmount(amount_to_set));
            } else {
                newPaymentline.amount_paid_native = due_amount;
                newPaymentline.set_amount(due_amount);
            }
            newPaymentline.update_currency_fields();
        }
        return newPaymentline;
    },

    is_paid() {
        const res = super.is_paid();
        if (res) {
            return true;
        }
        if (this.config.payment_tolerance) {
            const due = this.get_due();
            if (Math.abs(due) <= this.config.payment_tolerance) {
                return true;
            }
        }
        return false;
    },

    export_for_printing(baseUrl, headerData) {
        const res = super.export_for_printing(...arguments);
        const pos = this.config?.pos;
        
        // Inject custom configuration options from backend model into the JS receipt data
        res.receipt_theme = this.config.receipt_theme || 'classic';
        res.receipt_primary_color = this.config.receipt_primary_color || '#10b981';
        res.show_cashier_name = this.config.show_cashier_name !== undefined ? this.config.show_cashier_name : true;
        res.show_customer_name = this.config.show_customer_name !== undefined ? this.config.show_customer_name : true;
        res.show_discount_details = this.config.show_discount_details !== undefined ? this.config.show_discount_details : true;
        res.show_barcode = this.config.show_barcode !== undefined ? this.config.show_barcode : false;
        res.show_tax_details = this.config.show_tax_details !== undefined ? this.config.show_tax_details : true;
        
        res.show_lbp_dual_currency = this.config.show_lbp_dual_currency !== undefined ? this.config.show_lbp_dual_currency : true;
        
        // Custom logo URL generation
        if (this.config.custom_receipt_logo) {
            res.custom_receipt_logo_url = `/web/image?model=pos.config&id=${this.config.id}&field=custom_receipt_logo`;
        } else {
            res.custom_receipt_logo_url = false;
        }

        res.partner_name = this.partner_id?.name || false;

        // USD / LBP Dual Currency pricing conversion logic
        res.show_lbp_dual_currency_block = false;
        if (res.show_lbp_dual_currency && pos) {
            const counterCurrency = pos.getCounterCurrency();
            if (counterCurrency) {
                const exchangeRate = pos.getExchangeRate();
                const totalCounter = pos.toCounterAmount(this.get_total_with_tax());
                
                res.show_lbp_dual_currency_block = true;
                res.counter_currency_name = counterCurrency.name;
                res.counter_currency_symbol = counterCurrency.symbol || (counterCurrency.name === 'LBP' ? 'L.L.' : counterCurrency.name);
                res.lbp_exchange_rate = exchangeRate;
                res.lbp_exchange_rate_formatted = `1 USD = ${exchangeRate.toLocaleString('en-US')} LBP`;
                
                res.total_amount_lbp = totalCounter;
                res.total_amount_lbp_formatted = pos.formatCurrencyCustom(totalCounter, counterCurrency);
                
                const change = this.get_change() || 0;
                res.order_change_counter = pos.toCounterAmount(change);
                res.order_change_counter_formatted = pos.formatCurrencyCustom(res.order_change_counter, counterCurrency);
            }
        }

        return res;
    }
});
