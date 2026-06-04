/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class VanSalesUi extends Component {
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        // Partner is passed via action context
        this.partnerId = this.props.action.context.default_partner_id || this.props.action.context.partner_id;

        this.state = useState({
            products: [],
            cart: [],
            isLoading: true,
            isProcessing: false,
            currentView: "shop", // 'shop' or 'checkout'
            partnerName: "Unknown Customer",
            resultData: null,
        });

        onWillStart(async () => {
            if (!this.partnerId) {
                this.notification.add("No customer selected!", { type: "danger" });
                this.closeUI();
                return;
            }
            await this.fetchInitialData();
        });
    }

    async fetchInitialData() {
        try {
            // Fetch partner name
            const partner = await this.orm.read("res.partner", [this.partnerId], ["name"]);
            if (partner && partner.length > 0) {
                this.state.partnerName = partner[0].name;
            }

            // Fetch products WITH the customer's specific pricelist applied
            const products = await this.orm.call("van.sales.api", "get_customer_catalog", [
                this.partnerId
            ]);
            this.state.products = products;
        } catch (error) {
            this.notification.add("Error loading products: " + error.message, { type: "danger" });
        } finally {
            this.state.isLoading = false;
        }
    }

    get cartTotal() {
        return this.state.cart.reduce((total, item) => total + (item.price * item.qty), 0);
    }

    formatPrice(price) {
        // Simple formatter, in production use useService("company").currency
        return "$" + parseFloat(price).toFixed(2);
    }

    promptQuantity(product) {
        // Simple browser prompt for quantity (can be replaced by a custom OWL dialog)
        const qtyStr = window.prompt(`Enter quantity for ${product.name}:`, "1");
        if (qtyStr !== null) {
            const qty = parseFloat(qtyStr);
            if (!isNaN(qty) && qty > 0) {
                this.addToCart(product, qty);
            } else {
                this.notification.add("Invalid quantity entered.", { type: "warning" });
            }
        }
    }

    addToCart(product, qty) {
        const existing = this.state.cart.find(i => i.id === product.id);
        if (existing) {
            existing.qty += qty;
        } else {
            this.state.cart.push({
                id: product.id,
                name: product.name,
                price: product.lst_price,
                qty: qty
            });
        }
    }

    removeFromCart(productId) {
        this.state.cart = this.state.cart.filter(i => i.id !== productId);
    }

    clearCart() {
        if (window.confirm("Are you sure you want to clear the cart?")) {
            this.state.cart = [];
        }
    }

    async submitCheckout(payNow) {
        if (this.state.cart.length === 0) return;

        this.state.isProcessing = true;
        const cartItems = this.state.cart.map(item => ({
            product_id: item.id,
            qty: item.qty,
            price: item.price
        }));

        try {
            const result = await this.orm.call("van.sales.api", "checkout_cart", [
                this.partnerId,
                cartItems,
                payNow
            ]);

            if (result && result.success) {
                this.notification.add(
                    `Sale Order ${result.sale_order_name} successfully ${payNow ? "paid" : "created"}!`,
                    { type: "success" }
                );
                // Save the result data and switch the screen!
                this.state.resultData = result;
                this.state.currentView = "success";
            }
        } catch (error) {
            this.notification.add("Checkout Error: " + (error.data?.message || error.message), { type: "danger" });
        } finally {
            // ALWAYS turn off the loading spinner, even if it fails
            this.state.isProcessing = false;
        }
    }

    printReceipt() {
        if (!this.state.resultData || !this.state.resultData.invoice_id) return;

        const invoiceId = this.state.resultData.invoice_id;

        // Build the direct URL to the Odoo PDF generator
        const url = `/report/pdf/van_sales_touch.report_van_receipt_template/${invoiceId}`;

        // Open the PDF in a new tab (which triggers the download/print)
        window.open(url, '_blank');
    }

    // printReceipt() {
    //     if (!this.state.resultData || !this.state.resultData.invoice_id) return;

    //     // Target the specific 80mm QWeb report action we just created
    //     this.action.doAction({
    //         type: 'ir.actions.report',
    //         report_type: 'qweb-pdf',
    //         report_name: 'van_sales_touch.report_van_receipt_template',
    //         report_file: 'van_sales_touch.report_van_receipt_template',
    //         context: {
    //             active_ids: [this.state.resultData.invoice_id],
    //         }
    //     });
    // }

    closeUI() {
        // Instead of trying to "close a popup", we force Odoo to navigate 
        // back to the Customer's profile page.
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "res.partner",
            res_id: this.partnerId,
            views: [[false, "form"]],
            target: "current"
        });
    }
}

VanSalesUi.template = "van_sales_touch.VanSalesUi";

registry.category("actions").add("van_sales_touch.ui", VanSalesUi);
