import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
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
            const exchangeRate = pos.getCounterRate();
            const change = this.payment_method_id.type === 'cash' ? (this.pos_order_id.get_change() || 0) : 0;
            if (this.is_lbp && counterCurrency) {
                const amountPaid = counterCurrency.name === 'LBP'
                    ? Math.round(this.amount * exchangeRate)
                    : Number((this.amount * exchangeRate).toFixed(2));
                this.update({
                    amount_paid: amountPaid,
                    paid_currency_id: counterCurrency,
                    exchange_rate: exchangeRate,
                    paid_amount_counter: amountPaid,
                    paid_amount_base: 0,
                    change_counter: 0,
                    change_base: change,
                    counter_currency_id: counterCurrency,
                });
            } else {
                this.update({
                    amount_paid: this.amount,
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
        res.is_lbp = this.is_lbp;
        res.amount_paid = this.amount_paid;
        res.paid_currency_id = this.paid_currency_id;
        res.exchange_rate = this.exchange_rate;
        if (this.is_lbp) {
            res.lbp_amount_formatted = this.get_counter_amount_formatted();
        }
        return res;
    }
});
