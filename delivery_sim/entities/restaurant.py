from delivery_sim.utils.entity_type_utils import EntityType

class Restaurant:
    """
    Represents a restaurant in the delivery system.
    
    This is a simple entity with a fixed location that serves as the 
    source of orders. Unlike other entities, restaurants don't have
    state changes or complex behavior - they're primarily static 
    infrastructure elements.
    """
    
    def __init__(self, restaurant_id, location, price=None):
        """
        Initialize a new restaurant.

        Args:
            restaurant_id: Unique identifier for this restaurant
            location: [x, y] coordinates of the restaurant
            price: typical order value at this restaurant ($). None = no price
                   attribute (distance-only choice model). Set after layout
                   generation by delivery_sim.utils.restaurant_pricing, so the
                   location stream and the seed-42 layout are untouched.
        """
        self.restaurant_id = restaurant_id
        self.entity_type = EntityType.RESTAURANT
        self.location = location
        self.price = price

    def __str__(self):
        """String representation of the restaurant"""
        return (f"Restaurant(id={self.restaurant_id}, location={self.location}, "
                f"price={self.price})")