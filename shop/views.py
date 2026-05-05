from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from .forms import RegisterForm, RatingForm, CheckoutForm
from . import models
from django.db.models import Min, Max, Q, Avg
from . import sslcommerz
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt

# Create your views here.

# User Authentication
def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password = password)
        
        if user is not None:
            login(request, user)
            messages.success(request, 'Login successful.')
            return redirect('profile')
        else:
            messages.error(request, 'Invalid username or password')

    return render(request, 'shop/login.html')

def register_view(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)

        if form.is_valid():
            user = form.save()
            pass1 = form.cleaned_data.get('password1')
            user = authenticate(username=user.username, password= pass1)
            login(request, user)
            messages.success(request, 'Registration successful.')
            return redirect('profile')
    else:
        form = RegisterForm()

    return render(request, 'shop/register.html', {'form': form})

@login_required
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out.')
    return redirect('login')

# Home Page
def home(request):
    featured_products = models.Product.objects.filter(available=True).order_by('-created_at')[:8]
    categories = models.Category.objects.all()

    return render(request, 'shop/home.html', {'featured_products': featured_products, 'categories': categories})


# User Profile
@login_required
def profile(request):
    tab = request.GET.get('tab')
    orders = models.Order.objects.filter(user = request.user)
    completed_orders = orders.filter(status = 'delivered')
    total_spent = sum(order.get_total_cost() for order in orders)
    order_history_active = (tab == 'orders')
    
    return render(request, 'shop/profile.html', {
        'user' : request.user,
        'orders' : orders,
        'completed_orders' : completed_orders,
        'total_spent' : total_spent,
        'order_history_active' : order_history_active
    })

def product_list(request, category_slug= None):
    category = None
    categories = models.Category.objects.all()
    products = models.Product.objects.filter(available=True)

    if category_slug:
        category = get_object_or_404(models.Category, slug = category_slug)
        products = products.filter(category=category)
    
    min_price = products.aggregate(Min('price'))['price__min']
    max_price = products.aggregate(Max('price'))['price__max']

    if request.GET.get('min_price'):
        min_price_filter = request.GET.get('min_price')
        products = products.filter(price__gte=min_price_filter)

    if request.GET.get('max_price'):
        max_price_filter = request.GET.get('max_price')
        products = products.filter(price__lte=max_price_filter)
    
    if request.GET.get('rating'):
    
        products = products.annotate(avg_rating=Avg('ratings__rating')).filter(avg_rating= request.GET.get('rating'))
    
    if request.GET.get('search'):
        query = request.GET.get('search')
        products = products.filter(
            Q(name__icontains=query) | 
            Q(description__icontains=query) | 
            Q(category__name__icontains=query)
        )
    
    
    return render(request, 'shop/product_list.html',{
        'category': category,
        'categories': categories,
        'products': products,
        'min_price': min_price,
        'max_price': max_price,
    })

# Product Detail
def product_detail(request, slug):
    product =  get_object_or_404(models.Product, slug=slug, available=True)
    related_products = models.Product.objects.filter(category = product.category).exclude(id = product.id)

    user_rating = None

    if request.user.is_authenticated:
        try: 
            user_rating = models.Rating.objects.get(product = product, user = request.user)
        except models.Rating.DoesNotExist:
            pass
    
    rating_form = RatingForm(instance=user_rating)

    return render(request, 'shop/product_detail.html', {
        'product': product,
        'related_products': related_products,
        'rating_form': rating_form,
        'user_rating': user_rating,
    })

@login_required
def rate_product(request, product_id):
    product = get_object_or_404(models.Product, id= product_id)

    ordered_items =  models.OrderItem.objects.filter(
        order__user = request.user,
        product = product,
        order__paid = True
    )
    if not ordered_items.exists():
        messages.error(request, 'You can only rate products you have purchased.')
        return redirect('product_detail', slug=product.slug)
    
    try:
        rating = models.Rating.objects.get(product= product, user = request.user)
    except models.Rating.DoesNotExist:
        rating = None
    
    if request.method == 'POST':
        form = RatingForm(request.POST, instance= rating)
        if form.is_valid():
            rating = form.save(commit=False)
            rating.product = product
            rating.user = request.user
            rating.save()
            messages.success(request, 'Your rating has been submitted.')
            return redirect('product_detail', slug=product.slug)
    else:
        form = RatingForm(instance= rating)
        
    return render(request, 'shop/rate_product.html', {
        'form': form, 
        'product': product
        })  

# Cart Section
# Add to cart
@login_required
def cart_add(request, product_id):
    product = get_object_or_404(models.Product, id = product_id)

    # check if cart exists in session
    try:
        cart = models.Cart.objects.get(user = request.user)
    
    except models.Cart.DoesNotExist:
        cart = models.Cart.objects.create(user = request.user)
    
    # check if the product is already in the cart or not
    try:
        cart_item = models.CartItem.objects.get(cart =  cart, product = product)
        cart_item.quantity += 1
        cart_item.save()

    except models.CartItem.DoesNotExist:
        models.CartItem.objects.create(cart =  cart, product = product, quantity = 1)
    
    messages.success(request, f'{product.name} has been added to cart.')
    return redirect('product_detail', slug=product.slug)

# Update cart
@login_required
def cart_update(request, product_id):
    cart = get_object_or_404(models.Cart, user = request.user)
    product = get_object_or_404(models.Product, id = product_id)
    cart_item = get_object_or_404(models.CartItem, cart = cart, product = product)

    quantity = int(request.POST.get('quantity', 1))

    if quantity <= 0:
        cart_item.delete()
        messages.success(request, f'{product.name} has been removed from cart.')
    else:
        cart_item.quantity = quantity
        cart_item.save()
        messages.success(request, f'Quantity for {product.name} has been updated.')
    return redirect('cart_detail')

# Remove from cart
@login_required
def cart_remove(request, product_id):
    cart =  get_object_or_404(models.Cart, user = request.user)
    product = get_object_or_404(models.Product, id = product_id)
    cart_item = get_object_or_404(models.CartItem, cart = cart, product = product)

    cart_item.delete()
    messages.success(request, f'{product.name} has been removed from cart.')
    return redirect('cart_detail')

# cart details
@login_required
def cart_detail(request):
    try:
        cart = models.Cart.objects.get(user = request.user)
    except models.Cart.DoesNotExist:
        cart = models.Cart.objects.create(user = request.user)
    
    return render(request, 'shop/cart.html', {'cart': cart})


# Checkout
@csrf_exempt # for securing payment 
@login_required
def checkout(request):
    try:
        cart = get_object_or_404(models.Cart, user = request.user)
        if not cart.items.exists():
            messages.error(request, 'Your cart is empty.')
            return redirect('cart_detail')
    
    except models.Cart.DoesNotExist:
        messages.error(request, 'Your cart is empty.')
        return redirect('cart_detail')
    
    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            order =  form.save(commit=False)
            order.user = request.user
            order.save()

            for item in cart.items.all():
                models.OrderItem.objects.create(
                    order = order,
                    product = item.product,
                    quantity = item.quantity,
                    price = item.product.price
                )
            
            cart.items.all().delete()
            request.session['order_id'] = order.id
            messages.success(request, 'Your order has been placed successfully.')
            return redirect('payment_process')
    else:
        form = CheckoutForm()
    return render(request, 'shop/checkout.html', {
        'cart': cart, 
        'form': form
        })

# Payment System

# Payment process
@csrf_exempt
@login_required
def payment_process(request, ):
    order_id = request.session.get('order_id')
    if not order_id:
        messages.error(request, 'No order found for payment.')
        return redirect('home')
    order =  get_object_or_404(models.Order, id = order_id, user = request.user)

    payment_data = sslcommerz.generate_sslcommerz_payment(request, order)
    if payment_data['status'] == 'SUCCESS':
        return redirect(payment_data['GatewayPageURL'])
    else:
        messages.error(request, 'Payment Gateway Error. Please try again.')
        return redirect('checkout')
    


# Successful Payment
@csrf_exempt
@login_required
def payment_success(request, order_id):
    order = get_object_or_404(models.Order, id  = order_id, user = request.user )

    order.paid = True
    order.status = 'processing'
    order.transaction_id = order.id 
    order.save()

    order_items = order.order_items.all()
    for item in order_items:
        product = item.product
        product.stock -= item.quantity

        if product.stock < 0:
            product.stock = 0
        
        product.save()
    
    # sending confermation email 
    sslcommerz.send_order_confirmation_email(order)

    #confermation 
    messages.success(request, 'Payment successful! Your order is being processed.')
    return render(request, 'shop/payment_success.html', {'order': order})

@csrf_exempt
@login_required
def payment_fail(request, order_id):
    order = get_object_or_404(models.Order, id = order_id, user = request.user)
    order.status = 'canceled'
    order.save()
    messages.error(request, 'Payment failed! Please try again.')
    return redirect('checkout')

@csrf_exempt
@login_required
def payment_cancel(request, order_id):
    order = get_object_or_404(models.Order, id = order_id, user = request.user)
    order.status = 'canceled'
    order.save()
    messages.info(request, 'Payment canceled.')
    return redirect('cart_detail')
    
