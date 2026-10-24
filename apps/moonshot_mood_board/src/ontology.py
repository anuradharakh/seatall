"""The vibe ontology: 35 dimensions, each with positive and negative descriptions.

Copied from notebooks/vibe_ontology_experiment.ipynb (a working start, not final).
"""

ATMOSPHERE_ONTOLOGY = {
    "cozy": {
        "positive": [
            (
                "warm, enveloping, comfortable ambiance with soft light, "
                "close-scale seating, tactile materials, and a sense of refuge"
            ),
            (
                "snug, comfortable, inviting atmosphere that feels warm, "
                "personal, and easy to settle into"
            )
        ],
        "negative": [
            (
                "cold, stark, cavernous, exposed atmosphere with harsh light "
                "and an impersonal feeling"
            )
        ]
    },

    "relaxed": {
        "positive": [
            (
                "low-pressure, unhurried, easygoing atmosphere where people "
                "can linger and feel comfortable"
            ),
            (
                "calm, laid-back social energy without urgency, intensity, "
                "or formality"
            )
        ],
        "negative": [
            (
                "frantic, high-pressure, chaotic, rushed, or intensely energetic atmosphere"
            )
        ]
    },

    "intimate": {
        "positive": [
            (
                "small-scale intimate atmosphere with close seating, visual privacy, "
                "soft light, and a sense of personal space"
            )
        ],
        "negative": [
            (
                "large open cavernous atmosphere with little privacy and highly exposed seating"
            )
        ]
    },

    "romantic": {
        "positive": [
            (
                "romantic atmosphere with soft warm light, visual intimacy, "
                "elegant details, and a sense of closeness"
            )
        ],
        "negative": [
            (
                "functional, impersonal, brightly lit atmosphere with little intimacy"
            )
        ]
    },

    "lively": {
        "positive": [
            (
                "animated social atmosphere with visible activity, conversation, "
                "movement, and energetic shared space"
            )
        ],
        "negative": [
            (
                "still, empty, subdued atmosphere with minimal social activity"
            )
        ]
    },

    "high_energy": {
        "positive": [
            (
                "intense energetic atmosphere with movement, crowds, strong visual stimulation, "
                "and a fast social pace"
            )
        ],
        "negative": [
            (
                "slow, subdued, restrained atmosphere with minimal stimulation"
            )
        ]
    },

    "conversational": {
        "positive": [
            (
                "conversation-friendly atmosphere with comfortable seating, "
                "personal spacing, and low visual intensity"
            )
        ],
        "negative": [
            (
                "overstimulating atmosphere dominated by crowd intensity, "
                "performance energy, or highly distracting activity"
            )
        ]
    },

    "casual": {
        "positive": [
            (
                "informal, approachable, low-pressure atmosphere without ceremonial "
                "or highly polished presentation"
            )
        ],
        "negative": [
            (
                "highly formal, ceremonial, exclusive, or rigidly polished atmosphere"
            )
        ]
    },

    "upscale": {
        "positive": [
            (
                "refined, polished atmosphere with deliberate design, premium finishes, "
                "visual restraint, and elevated presentation"
            )
        ],
        "negative": [
            (
                "rough, purely utilitarian, inexpensive-looking, improvised atmosphere"
            )
        ]
    },

    "playful": {
        "positive": [
            (
                "playful expressive atmosphere with whimsical details, bold visual choices, "
                "interactive elements, or a sense of fun"
            )
        ],
        "negative": [
            (
                "strictly restrained, serious, conservative atmosphere with little visual play"
            )
        ]
    },

    "low_key": {
        "positive": [
            (
                "understated, discreet, unshowy atmosphere with restrained social energy "
                "and little spectacle"
            )
        ],
        "negative": [
            (
                "flashy, highly performative, attention-seeking atmosphere built around spectacle"
            )
        ]
    },

    "celebratory": {
        "positive": [
            (
                "festive social atmosphere suited to shared celebration, visible excitement, "
                "group interaction, and special occasions"
            )
        ],
        "negative": [
            (
                "solitary, restrained, functional atmosphere with little sense of celebration"
            )
        ]
    }
}

DECOR_ONTOLOGY = {
    "warm_dim_lighting": {
        "positive": [
            "warm amber illumination, dim lamps, soft pools of light, and low overall brightness"
        ],
        "negative": [
            "bright cool white illumination, fluorescent light, or harsh overhead brightness"
        ]
    },

    "candlelit": {
        "positive": [
            "visible candles, small points of flame, candlelit tables, and intimate flickering light"
        ],
        "negative": [
            "no candlelight, uniformly bright illumination, and purely functional lighting"
        ]
    },

    "natural_light": {
        "positive": [
            "abundant daylight, large windows, skylights, and a bright sunlit interior"
        ],
        "negative": [
            "windowless or very dark interior with minimal natural daylight"
        ]
    },

    "neon_lighting": {
        "positive": [
            "visible neon signs, saturated colored glow, luminous colored accents, and electric lighting"
        ],
        "negative": [
            "neutral illumination with no colorful luminous accents"
        ]
    },

    "exposed_brick": {
        "positive": [
            "visible exposed brick walls and textured masonry surfaces"
        ],
        "negative": [
            "smooth plain walls with no visible brick or masonry texture"
        ]
    },

    "warm_wood": {
        "positive": [
            "prominent warm wood surfaces, timber furniture, wood paneling, and natural brown tones"
        ],
        "negative": [
            "predominantly cold metal, glass, plastic, or concrete surfaces with little visible wood"
        ]
    },

    "greenery": {
        "positive": [
            "abundant indoor plants, hanging greenery, botanical elements, vines, flowers, or garden-like decor"
        ],
        "negative": [
            "no visible plants or botanical elements"
        ]
    },

    "minimalist_modern": {
        "positive": [
            "clean geometric forms, restrained palette, uncluttered surfaces, modern simplicity, and sparse decor"
        ],
        "negative": [
            "densely layered decoration, visual clutter, ornate detail, and eclectic objects"
        ]
    },

    "industrial": {
        "positive": [
            "exposed pipes, structural metal, concrete, warehouse details, raw surfaces, and utilitarian fixtures"
        ],
        "negative": [
            "soft ornamental finishes with no raw structural or industrial elements"
        ]
    },

    "vintage_retro": {
        "positive": [
            "vintage furnishings, retro fixtures, aged materials, antique details, and nostalgic design references"
        ],
        "negative": [
            "strictly contemporary new-build design with no historical or retro references"
        ]
    },

    "maximalist_eclectic": {
        "positive": [
            "layered patterns, many decorative objects, bold color combinations, mixed styles, and dense visual detail"
        ],
        "negative": [
            "sparse restrained decor with minimal objects and little visual layering"
        ]
    },

    "art_filled": {
        "positive": [
            "prominent paintings, murals, sculptures, gallery walls, installations, or expressive artwork"
        ],
        "negative": [
            "plain undecorated walls with little or no visible artwork"
        ]
    },

    "plush_textiles": {
        "positive": [
            "velvet, upholstered seating, soft fabrics, curtains, cushions, and tactile luxurious textiles"
        ],
        "negative": [
            "hard utilitarian surfaces with little upholstery or soft textile detail"
        ]
    },

    "booth_seating": {
        "positive": [
            "visible booths, banquettes, enclosed bench seating, or semi-private upholstered seating"
        ],
        "negative": [
            "only exposed standalone chairs or open communal seating"
        ]
    },

    "communal_seating": {
        "positive": [
            "long shared tables, communal benches, group-oriented seating, and open social arrangements"
        ],
        "negative": [
            "small isolated tables designed primarily for private pairs"
        ]
    },

    "rooftop_skyline": {
        "positive": [
            "elevated outdoor setting with visible skyline, high-rise views, or panoramic city scenery"
        ],
        "negative": [
            "ground-level enclosed setting with no elevated city view"
        ]
    },

    "patio_garden": {
        "positive": [
            "outdoor patio, courtyard, garden seating, planters, trees, or open-air botanical surroundings"
        ],
        "negative": [
            "fully enclosed interior with no visible outdoor garden or patio elements"
        ]
    }
}

OCCASION_ONTOLOGY = {
    "date_night": {
        "positive": [
            "suited to a focused two-person outing with intimacy, visual appeal, and a sense of occasion"
        ],
        "negative": [
            "primarily functional or chaotic environment with little intimacy for two people"
        ]
    },

    "group_hangout": {
        "positive": [
            "suited to several friends socializing together with flexible seating and shared social energy"
        ],
        "negative": [
            "strongly isolated, formal, or pair-oriented setting that makes group interaction difficult"
        ]
    },

    "birthday": {
        "positive": [
            "suited to a social birthday celebration with group interaction and a memorable atmosphere"
        ],
        "negative": [
            "highly restrained functional atmosphere with little support for celebration"
        ]
    },

    "casual_drinks": {
        "positive": [
            "suited to easy low-pressure drinks and conversation without requiring a formal occasion"
        ],
        "negative": [
            "highly ceremonial or intensely performance-focused experience"
        ]
    },

    "special_occasion": {
        "positive": [
            "memorable elevated setting suited to an anniversary, milestone, or important celebration"
        ],
        "negative": [
            "ordinary purely functional setting with little sense of occasion"
        ]
    },

    "daytime_social": {
        "positive": [
            "bright welcoming daytime atmosphere suited to brunch, coffee, or relaxed daytime socializing"
        ],
        "negative": [
            "strongly late-night, dark, high-intensity atmosphere"
        ]
    }
}

VIBE_ONTOLOGY = {
    "atmosphere": ATMOSPHERE_ONTOLOGY,
    "decor": DECOR_ONTOLOGY,
    "occasion": OCCASION_ONTOLOGY
}
