import { OpeningControlPopup } from "@point_of_sale/app/store/opening_control_popup/opening_control_popup";
import { patch } from "@web/core/utils/patch";
import { parseFloat } from "@web/views/fields/parsers";
import { RPCError } from "@web/core/network/rpc";

patch(OpeningControlPopup.prototype, {
    setup() {
        super.setup();
        if (this.pos.showLbpDualCurrency) {
            const startBase = this.pos.session.opening_cash_base || 0;
            const startCounter = this.pos.session.opening_cash_counter || 0;
            this.state.openingCashBase = this.env.utils.formatCurrency(startBase, false);
            this.state.openingCashCounter = this.env.utils.formatCurrency(startCounter, false);
            this.state.openingCash = this.env.utils.formatCurrency(
                startBase + startCounter / this.pos.getCounterRate(),
                false
            );
        }
    },

    handleInputChange() {
        if (this.pos.showLbpDualCurrency) {
            const baseVal = this.env.utils.isValidFloat(this.state.openingCashBase) ? parseFloat(this.state.openingCashBase) : 0;
            const counterVal = this.env.utils.isValidFloat(this.state.openingCashCounter) ? parseFloat(this.state.openingCashCounter) : 0;
            const rate = this.pos.getCounterRate();
            const total = baseVal + counterVal / rate;
            this.state.openingCash = this.env.utils.formatCurrency(total, false);
        } else {
            super.handleInputChange();
        }
        this.state.notes = "";
    },

    async confirm() {
        if (!this.pos.showLbpDualCurrency) {
            return super.confirm();
        }
        try {
            const baseVal = this.env.utils.isValidFloat(this.state.openingCashBase) ? parseFloat(this.state.openingCashBase) : 0;
            const counterVal = this.env.utils.isValidFloat(this.state.openingCashCounter) ? parseFloat(this.state.openingCashCounter) : 0;
            const total = parseFloat(this.state.openingCash);
            
            await this.pos.data.call(
                "pos.session",
                "set_opening_control_split",
                [this.pos.session.id, total, this.state.notes, baseVal, counterVal],
                {},
                true
            );
        } catch (error) {
            if (
                error instanceof RPCError &&
                error.data.name === "odoo.exceptions.MissingError" &&
                (await this.pos.isSessionDeleted())
            ) {
                return window.location.reload();
            }
            throw error;
        }
        this.pos.session.state = "opened";
        this.props.close();
    }
});
