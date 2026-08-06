MOCK_USERS = {
    "user_001": {
        "user_id": "user_001",
        "name": "Alberto",
        "email": "albertoavilae@gmail.com",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegetarian"],
            "cuisines": ["Japanese", "Italian", "Indian"],
            "budget_per_person": 40,
            "vibe": ["casual", "quiet"],
            "avoid": ["seafood"],
            "max_distance_miles": 5,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Friday 6 PM - 7 PM"],
        },
    },
    "user_002": {
        "user_id": "user_002",
        "name": "Beste",
        "email": "bestekarnibat@uchicago.edu",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": [],
            "cuisines": ["Japanese", "Mexican", "Pizza"],
            "budget_per_person": 60,
            "vibe": ["lively", "casual"],
            "avoid": [],
            "max_distance_miles": 8,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Saturday 1 PM - 3 PM"],
        },
    },
    "user_003": {
        "user_id": "user_003",
        "name": "Minhae",
        "email": "prmink999@gmail.com",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegan"],
            "cuisines": ["Thai", "Korean", "Mediterranean"],
            "budget_per_person": 35,
            "vibe": ["cozy", "quiet"],
            "avoid": ["steakhouse"],
            "max_distance_miles": 4,
        },
        "calendar": {
            "connected": False,
            "provider": None,
            "mock_busy_slots": [],
        },
    },
    "user_004": {
        "user_id": "user_004",
        "name": "Anu",
        "email": "anuradharakh99@gmail.com",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegetarian"],
            "cuisines": ["Japanese", "Italian", "Indian"],
            "budget_per_person": 40,
            "vibe": ["casual", "quiet"],
            "avoid": ["seafood"],
            "max_distance_miles": 5,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Friday 6 PM - 7 PM"],
        },
    },
    "guest_001": {
        "user_id": "guest_001",
        "name": "Guest",
        "email": None,
        "member_type": "guest",
        "preferences": {},
        "calendar": {
            "connected": False,
            "provider": None,
            "mock_busy_slots": [],
        },
    },
}


MOCK_GROUPS = {
    "seatall_team": {
        "group_id": "seatall_team",
        "name": "SeatAll Team",
        "member_ids": ["user_001", "user_002", "user_003", "user_004"],
    },
    "dinner_duo": {
        "group_id": "dinner_duo",
        "name": "Dinner Duo",
        "member_ids": ["user_001", "user_002"],
    },
    "veg_friends": {
        "group_id": "veg_friends",
        "name": "Veg Friends",
        "member_ids": ["user_001", "user_003", "user_004"],
    },
}