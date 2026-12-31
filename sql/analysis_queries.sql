SELECT order_month, COUNT(*) orders, SUM(total_payment) revenue FROM fact_orders GROUP BY order_month ORDER BY order_month;
SELECT product_category_name_english category, SUM(price) revenue FROM fact_order_items GROUP BY category ORDER BY revenue DESC LIMIT 10;
SELECT customer_state, COUNT(*) orders, AVG(delivery_days) avg_delivery_days, AVG(review_score) avg_review FROM fact_orders GROUP BY customer_state ORDER BY orders DESC LIMIT 10;
