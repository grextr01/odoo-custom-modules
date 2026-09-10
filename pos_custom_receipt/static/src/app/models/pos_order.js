import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {
    add_paymentline(payment_method) {
        const newPaymentline = super.add_paymentline(...arguments);
        if (newPaymentline && this.config.show_lbp_dual_currency) {
            newPaymentline.set_amount(0);
            newPaymentline.update({ is_lbp: !!payment_method.is_counter_currency });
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
        
        // Inject custom configuration options from backend model into the JS receipt data
        res.receipt_theme = this.config.receipt_theme || 'classic';
        res.receipt_primary_color = this.config.receipt_primary_color || '#10b981';
        res.show_cashier_name = this.config.show_cashier_name !== undefined ? this.config.show_cashier_name : true;
        res.show_customer_name = this.config.show_customer_name !== undefined ? this.config.show_customer_name : true;
        res.show_discount_details = this.config.show_discount_details !== undefined ? this.config.show_discount_details : true;
        res.show_barcode = this.config.show_barcode !== undefined ? this.config.show_barcode : false;
        res.show_tax_details = this.config.show_tax_details !== undefined ? this.config.show_tax_details : true;
        
        res.show_lbp_dual_currency = this.config.show_lbp_dual_currency !== undefined ? this.config.show_lbp_dual_currency : true;
        
        // Custom logo URL generation (optimized using Odoo standard /web/image route)
        if (this.config.custom_receipt_logo) {
            res.custom_receipt_logo_url = `/web/image?model=pos.config&id=${this.config.id}&field=custom_receipt_logo`;
        } else {
            res.custom_receipt_logo_url = false;
        }

        // Add additional clean fields to display customer name
        res.partner_name = this.partner_id?.name || false;

        // USD / LBP Dual Currency pricing conversion logic
        res.show_lbp_dual_currency_block = false;
        if (res.show_lbp_dual_currency) {
            const posCurrency = this.currency;
            if (this.config.counter_currency_id) {
                const counterId = typeof this.config.counter_currency_id === 'object' 
                    ? this.config.counter_currency_id.id 
                    : this.config.counter_currency_id;
                    
                const allCurrencies = this.models["res.currency"].getAll();
                const counterCurrency = allCurrencies.find(c => c.id === counterId);
                if (counterCurrency) {
                    const usdCurrency = posCurrency.name === 'USD' ? posCurrency : (counterCurrency.name === 'USD' ? counterCurrency : null);
                    const lbpCurrency = posCurrency.name === 'LBP' ? posCurrency : (counterCurrency.name === 'LBP' ? counterCurrency : null);
                    
                    // Core math: Calculate exchange rate if one is USD and one is LBP
                    let exchangeRate = 1.0;
                    if (usdCurrency && lbpCurrency) {
                        const usdRate = usdCurrency.rate || 1.0;
                        const lbpRate = lbpCurrency.rate || 1.0;
                        exchangeRate = lbpRate / usdRate;
                    } else {
                        // General counter rate relative to main
                        const mainRate = posCurrency.rate || 1.0;
                        const counterRate = counterCurrency.rate || 1.0;
                        exchangeRate = counterRate / mainRate;
                    }
                    
                    // Convert total from main to counter currency
                    const totalAmountMain = this.get_total_with_tax();
                    const mainRate = posCurrency.rate || 1.0;
                    const counterRate = counterCurrency.rate || 1.0;
                    const conversionRate = counterRate / mainRate;
                    const totalAmountCounter = totalAmountMain * conversionRate;
                    
                    res.show_lbp_dual_currency_block = true;
                    res.counter_currency_name = counterCurrency.name;
                    res.lbp_exchange_rate = exchangeRate;
                    
                    // Format exchange rate: if LBP is involved, show "1 USD = X LBP", otherwise just general rate
                    if (usdCurrency && lbpCurrency) {
                        res.lbp_exchange_rate_formatted = this.format_currency_custom(exchangeRate, lbpCurrency);
                    } else {
                        res.lbp_exchange_rate_formatted = `1 ${posCurrency.symbol || posCurrency.name} = ${exchangeRate.toFixed(4)} ${counterCurrency.symbol || counterCurrency.name}`;
                    }
                    
                    res.total_amount_lbp = totalAmountCounter;
                    res.total_amount_lbp_formatted = this.format_currency_custom(totalAmountCounter, counterCurrency);
                }
            }
        }

        return res;
    },

    format_currency_custom(amount, currency) {
        if (!currency) {
            return amount.toString();
        }
        const decimals = currency.decimal_places !== undefined ? currency.decimal_places : 0;
        // Native clean formatting with thousands separator
        const formattedAmount = amount.toLocaleString('en-US', {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        });
        if (currency.position === 'after') {
            return `${formattedAmount} ${currency.symbol || currency.name}`;
        } else {
            return `${currency.symbol || currency.name} ${formattedAmount}`;
        }
    }
});
