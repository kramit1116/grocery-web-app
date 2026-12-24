"""Picks a drawing for a product from the words in its name, then from its category, then a shopping bag."""
import re

# The first rule that matches wins, so what a thing has been made into comes before what it was made from:
# "banana chips" are chips and "mango juice" is juice.
BY_NAME = [
    ('soap', 'soap|sabun|handwash|hand wash|साबुन'),
    ('toothpaste', 'toothpaste|tooth paste|toothbrush|tooth brush|manjan|dant kanti|colgate'),
    ('shampoo', 'shampoo|conditioner|hair oil|lotion'),
    ('detergent', 'detergent|washing powder|surf|bleach'),
    ('cleaner', 'cleaner|phenyl|harpic|sanitiser|sanitizer|dishwash|dish wash|vim|jhadu|broom|mop|scrub|freshener'),
    ('jam', 'jam|peanut butter|honey|shahad|pickle|achar|achaar|अचार'),
    ('ketchup', 'ketchup|sauce|chutney'),
    ('chips', 'chips|crisps|wafer|wafers|kurkure'),
    ('namkeen', 'namkeen|bhujia|sev|mixture|chivda|popcorn|नमकीन'),
    ('biscuit', 'biscuit|biscuits|cookie|cookies|rusk|toast|parle|बिस्कुट'),
    ('chocolate', 'chocolate|toffee|candy|mithai|sweets|ladoo|laddu|barfi|burfi'),
    ('noodles', 'noodles|maggi|pasta|macaroni|vermicelli|sewai|seviyan'),
    ('bread', 'bread|pav|bun|roti|paratha|cake'),
    ('juice', 'juice|sharbat|squash|frooti|maaza|jaljeera'),
    ('cola', 'cola|soda|cold drink|soft drink|pepsi|thums up|sprite|limca|fanta'),
    ('coffee', 'coffee|कॉफ़ी|कॉफी'),
    ('tea', 'tea|chai|chaipatti|chai patti|चाय'),
    ('water', 'water|pani|bisleri|पानी'),
    ('ghee', 'ghee|घी'),
    ('oil', 'oil|tel|refined|तेल'),
    ('cheese', 'cheese'),
    ('paneer', 'paneer|tofu|पनीर'),
    ('curd', 'curd|dahi|yogurt|yoghurt|lassi|chaas|buttermilk|raita|दही'),
    ('butter', 'butter|makhan|makkhan|margarine|मक्खन'),
    ('milk', 'milk|doodh|dudh|cream|malai|दूध'),
    ('eggs', 'egg|eggs|anda|ande|अंडा'),
    ('chilli_powder', 'chilli powder|chili powder|mirchi powder|mirch powder|lal mirch|red chilli|red chili'),
    ('turmeric', 'turmeric|haldi|हल्दी'),
    ('spices', 'masala|jeera|cumin|dhaniya powder|coriander powder|hing|asafoetida|clove|laung|elaichi|cardamom|dalchini|cinnamon|pepper powder|kali mirch|black pepper|rai|methi dana|saunf|ajwain|spice|spices|मसाला'),
    ('salt', 'salt|namak|नमक'),
    ('sugar', 'sugar|cheeni|chini|shakkar|gud|jaggery|चीनी'),
    ('atta', 'atta|flour|maida|besan|sooji|suji|rava|sattu|आटा'),
    ('rice', 'rice|chawal|chaval|basmati|poha|murmura|चावल'),
    ('dal', 'dal|daal|dhal|lentil|lentils|moong|masoor|urad|toor|arhar|दाल'),
    ('chana', 'chana|chole|rajma|lobia|beans|kabuli|peanut|peanuts|moongphali|cashew|kaju|almond|badam|kishmish|raisin|dry fruit|oats|cornflakes|muesli|dalia'),
    ('banana', 'banana|bananas|kela|kele|केला'),
    ('pineapple', 'pineapple|ananas'),
    ('apple', 'apple|apples|seb|सेब'),
    ('mango', 'mango|mangoes|aam|kairi|आम'),
    ('orange', 'orange|oranges|santra|santara|mosambi|kinnow|narangi|संतरा'),
    ('grapes', 'grapes|grape|angoor|अंगूर'),
    ('papaya', 'papaya|papita|पपीता'),
    ('guava', 'guava|amrood|amrud|अमरूद'),
    ('pomegranate', 'pomegranate|anar|अनार'),
    ('watermelon', 'watermelon|water melon|tarbooz|tarbuj|kharbuja|melon'),
    ('lemon', 'lemon|lemons|lime|nimbu|neembu|नींबू'),
    ('coconut', 'coconut|nariyal|नारियल'),
    ('potato', 'potato|potatoes|aloo|alu|aalu|आलू'),
    ('onion', 'onion|onions|pyaz|pyaaz|kanda|प्याज़|प्याज'),
    ('tomato', 'tomato|tomatoes|tamatar|टमाटर'),
    ('chilli', 'chilli|chillies|chili|mirch|mirchi|मिर्च'),
    ('capsicum', 'capsicum|shimla mirch'),
    ('spinach', 'spinach|palak|methi|coriander|dhaniya|dhania|mint|pudina|saag|sarson|lettuce|पालक|धनिया'),
    ('carrot', 'carrot|carrots|gajar|mooli|radish|गाजर'),
    ('cauliflower', 'cauliflower|gobi|gobhi|phool gobi|broccoli|गोभी'),
    ('cabbage', 'cabbage|patta gobi|patta gobhi|band gobi|bandh gobi'),
    ('brinjal', 'brinjal|baingan|eggplant|aubergine|बैंगन'),
    ('okra', 'okra|bhindi|lady finger|ladies finger|ladyfinger|भिंडी'),
    ('peas', 'peas|matar|mutter|मटर'),
    ('garlic', 'garlic|lehsun|lahsun|लहसुन'),
    ('ginger', 'ginger|adrak|अदरक'),
    ('cucumber', 'cucumber|kheera|khira|kakdi|lauki|bottle gourd|tori|turai|karela|खीरा'),
]

# "Shimla mirch" is a capsicum and "patta gobi" a cabbage: these are looked for before the shorter words.
FIRST = ('capsicum', 'cabbage')

BY_CATEGORY = [
    ('apple', 'fruit|fruits|phal'),
    ('cauliflower', 'vegetable|vegetables|veggies|sabzi|sabji'),
    ('milk', 'dairy'),
    ('bread', 'bakery'),
    ('oil', 'oil|oils'),
    ('spices', 'spice|spices|masala'),
    ('dal', 'pulses|dal|dals'),
    ('atta', 'staple|staples|grain|grains|atta|flour'),
    ('namkeen', 'snack|snacks|namkeen'),
    ('juice', 'drink|drinks|beverage|beverages'),
    ('detergent', 'household|cleaning|cleaners|home'),
    ('soap', 'care|personal|bath|beauty'),
]


def _words(text):
    # Split on spaces and punctuation only: \w does not cover the vowel signs of Hindi.
    return ' %s ' % ' '.join(re.split(r'[\s\d.,;:!?()\[\]{}/\\&+*\'"_|-]+', (text or '').lower()))


def _first_match(text, rules):
    words = _words(text)
    for picture, keywords in rules:
        if any(f' {keyword} ' in words for keyword in keywords.split('|')):
            return picture
    return None


def picture_for(name, category=''):
    ordered = sorted(BY_NAME, key=lambda rule: rule[0] not in FIRST)
    return _first_match(name, ordered) or _first_match(category, BY_CATEGORY) or 'bag'
