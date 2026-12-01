The Soda Dream website is an online store where customers can order menu items and customized orders from the Soda Dream shop and schedule them for pickup. Staff and admin can also login to the online shop to manage menu items and fulfill orders. This web app will give Soda Dream customers a convenient way to skip the line by ordering their treats online and earn loyalty rewards. It will also give staff an easy way to manage customer orders, update menu items, and keep track of rewards accounts.

Users: 
employees, customers, admin

Workflows:
•	Place order – customer logs in, browses menu, adds menu items to cart, selects desired pickup time, and checks out. Customers add card or gift card information for payment. Customer completes checkout and is able to track their order on the site.
•	Fulfill order – employees receive order on website, prepare order, and mark order as ready
•	Rewards – customers earn points for their orders (per dollar amount spent) and can redeem points for specified rewards items. Employees can add customer rewards phone number to in-store orders so customers can still earn rewards benefits.
•	In-store ordering – employees can create orders from the web app in-store to be fulfilled for walk in customers
•	Manage menu items – admin can update menu items, pricing, and photos to easily keep menu up-to-date

Business rules:
•	Only logged-in customers can place online orders
•	Sold-out items can’t be added to the cart
•	Timeslots are available every 15-minutes during store hours
•	Each pickup slot has a maximum number of orders and will be removed from customer view once full
•	The order total is calculated based on item price, any add-ins, and sales tax. Redeemed rewards and gift cards will be subtracted from the total price.
•	Gift cards are automatically saved to customer accounts, and their balance will be updated after each use
•	Gift cards don’t expire
•	Once a gift card has been fully used, it is set to inactive and removed from customer view
•	Customers can only view their own account, rewards, and orders
•	Accounts and rewards are linked to unique phone numbers
•	Customers can only redeem their own rewards points
•	Employees and admin can redeem a customer’s rewards points for in-store checkout
•	Rewards points are calculated based on 1 point per dollar spent
•	New points post to a customer’s account once their order has been picked up
•	Customers cannot cancel an order once it has been placed
•	Only employees and admins can cancel an order
•	Only employees and admins can change order status
•	Order status flow is placed, preparing, ready, and picked up
•	In-store orders move straight to preparing to cut down on wait times
•	Only admins can edit and update menu items and prices
•	Employees can mark menu items as sold out so they are not displayed to customers

Technical Requirements
Authentication – employees, admins, and customers are able to login and out of their accounts
Authorization – each user is only allowed to preform actions based on the permissions for their user type
Customers can only place orders and redeem rewards accounts and gift cards
Employees can update order status, place in-store orders for customers, link rewards in-store, and mark menu items as     unavailable on the website
Admins can do everything an employee can do plus they can manage menu items, prices, and photos on the website
Data Models	- Models must include at least one one-to-many and one many-to-many relationship that support the application’s purpose.
Users create, view, update, and delete records through validated forms or an equivalent interface.
Search, Sort, Filtering, and Pagination	- A main list of records includes search, sort, filtering, and pagination.
Business Logic - The application enforces rules beyond basic CRUD, such as preventing conflicting reservations or restricting status changes. Good Django design is employed and all business logic is tested directly.
Verification - TDD used as appropriate, as shown in your commits or PROMPTS.md. Automated tests cover core workflows and access rules. You also verify behavior in the browser.

Data Models
User (custom, with a role field)
RewardsAccount
MenuCategory
MenuItem
Size
MenuItemSize
AddInCategory
AddIn
Order
OrderItem
OrderItemAddIn
OrderStatusChange
StoreHours
SlotOverride
Payment
GiftCard
GiftCardTransaction
PointsTransaction 
RewardItem
StoreSettings



Tech Stack
Python, Django, SQLite
- Package/environment manager: **uv**
- Tailwind CSS + DaisyUI via django-tailwind-cli
- HTMX + django-htmx for partial page updates
- Ruff (lint + format), pytest + pytest-django + factory_boy (tests)
