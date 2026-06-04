import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    setup(vals) {
        super.setup(...arguments);
        this.is_lbp = vals.is_lbp || false;
    },

    get_lbp_amount_formatted() {
        const usdAmount = this.get_amount();
        const pos = this.pos_order_id.config?.pos;
        if (pos) {
            return pos.formatCounterAmount(usdAmount);
        }
        
        // Fallback standard calculation if store is not accessible directly
        const allCurrencies = this.models["res.currency"].getAll();
        const lbpCurrency = allCurrencies.find(c => c.name === 'LBP');
        if (!lbpCurrency) {
            return "";
        }
        const usdCurrency = this.pos_order_id.currency;
        const usdRate = usdCurrency.rate || 1.0;
        const lbpRate = lbpCurrency.rate || 1.0;
        const exchangeRate = lbpRate / usdRate;
        const totalLBP = usdAmount * exchangeRate;
        
        const formattedAmount = Math.round(totalLBP).toLocaleString('en-US');
        if (lbpCurrency.position === 'after') {
            return `${formattedAmount} ${lbpCurrency.symbol || 'L.L.'}`;
        } else {
            return `${lbpCurrency.symbol || 'L.L.'} ${formattedAmount}`;
        }
    },

    export_for_printing() {
        const res = super.export_for_printing();
        res.is_lbp = this.is_lbp;
        if (this.is_lbp) {
            res.lbp_amount_formatted = this.get_lbp_amount_formatted();
        }
        return res;
    }
});
