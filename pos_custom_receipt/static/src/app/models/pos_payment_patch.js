import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    get_native_currency() {
        const pos = this.pos_order_id.config?.pos;
        if (this.is_lbp && pos) {
            return pos.getCounterCurrency() || pos.currency;
        }
        return pos?.currency || this.pos_order_id.currency;
    },

    get_native_amount() {
        if (this.amount_paid_native !== undefined && this.amount_paid_native !== null) {
            return this.amount_paid_native;
        }
        const pos = this.pos_order_id.config?.pos;
        if (this.is_lbp && pos) {
            return pos.toCounterAmount(this.get_amount());
        }
        return this.get_amount();
    },

    get_native_amount_formatted() {
        const pos = this.pos_order_id.config?.pos;
        const nativeCurr = this.get_native_currency();
        const nativeAmt = this.get_native_amount();
        if (pos) {
            return pos.formatCurrencyCustom(nativeAmt, nativeCurr);
        }
        return nativeAmt.toString();
    },

    get_counter_amount_formatted() {
        const amountMain = this.get_amount();
        const pos = this.pos_order_id.config?.pos;
        if (pos) {
            return pos.formatCounterAmount(amountMain);
        }
        return "";
    },

    set_amount(value) {
        super.set_amount(value);
        this.update_currency_fields();
    },

    update_currency_fields() {
        const pos = this.pos_order_id.config?.pos;
        if (pos && pos.showLbpDualCurrency) {
            const counterCurrency = pos.getCounterCurrency();
            const exchangeRate = pos.getExchangeRate();
            const change = this.payment_method_id.type === 'cash' ? (this.pos_order_id.get_change() || 0) : 0;
            if (this.is_lbp && counterCurrency) {
                const nativeAmt = this.amount_paid_native !== undefined && this.amount_paid_native !== null
                    ? this.amount_paid_native
                    : (counterCurrency.name === 'LBP'
                        ? Math.round(pos.toCounterAmount(this.amount))
                        : Number(pos.toCounterAmount(this.amount).toFixed(2)));
                this.update({
                    amount_paid: nativeAmt,
                    amount_paid_native: nativeAmt,
                    amount_converted_base: this.amount,
                    paid_currency_id: counterCurrency,
                    exchange_rate: exchangeRate,
                    paid_amount_counter: nativeAmt,
                    paid_amount_base: 0,
                    change_counter: 0,
                    change_base: change,
                    counter_currency_id: counterCurrency,
                });
            } else {
                this.update({
                    amount_paid: this.amount,
                    amount_paid_native: this.amount,
                    amount_converted_base: this.amount,
                    paid_currency_id: pos.currency,
                    exchange_rate: 1.0,
                    paid_amount_counter: 0,
                    paid_amount_base: this.amount,
                    change_counter: 0,
                    change_base: change,
                    counter_currency_id: counterCurrency,
                });
            }
        } else {
            const change = this.payment_method_id.type === 'cash' ? (this.pos_order_id.get_change() || 0) : 0;
            this.update({
                amount_paid: this.amount,
                amount_paid_native: this.amount,
                amount_converted_base: this.amount,
                paid_currency_id: this.pos_order_id.currency,
                exchange_rate: 1.0,
                paid_amount_counter: 0,
                paid_amount_base: this.amount,
                change_counter: 0,
                change_base: change,
                counter_currency_id: null,
            });
        }
    },

    export_for_printing() {
        const res = super.export_for_printing();
        const pos = this.pos_order_id.config?.pos;
        const nativeCurrency = this.get_native_currency();
        const nativeAmount = this.get_native_amount();
        
        res.is_lbp = this.is_lbp;
        res.amount_paid_native = nativeAmount;
        res.amount_converted_base = this.amount;
        res.paid_currency_id = this.paid_currency_id;
        res.exchange_rate = this.exchange_rate;
        res.currency_name = nativeCurrency ? nativeCurrency.name : "";
        res.currency_symbol = nativeCurrency ? (nativeCurrency.symbol || nativeCurrency.name) : "";
        res.formatted_native_amount = pos ? pos.formatCurrencyCustom(nativeAmount, nativeCurrency) : `${nativeAmount}`;
        res.formatted_base_amount = pos ? pos.formatCurrencyCustom(this.amount, pos.currency) : `${this.amount}`;
        res.lbp_amount_formatted = this.is_lbp ? res.formatted_native_amount : "";
        return res;
    }
});
