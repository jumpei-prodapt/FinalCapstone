"""Common Indian given names and surnames, for the gateway's name check (ADR-040, W24).

The recognisers find names by capitals and cue words (ADR-031), so a name written in lower
case or ALL CAPS without a cue passes them. The gateway also looks for these words in any
case, outside tokens, and holds the call when one is there. The list was written for this
check from general knowledge of common names across Indian regions and communities; words
that are also ordinary English or motor-claim words were left out ("more", "ram", "dev",
"rose", "joy", and after the review of 2026-12-12 "bharat" for Bharat Stage and Bharat
Benz, "bose" for car audio). A name outside the list is not caught by this check.

The gateway uses it for that check. Intake uses it in one place only: a business name
whose head holds a listed word is not left readable (recognisers.organisations, ADR-094),
so a change to the list changes intake tokenisation too and makes the eval recording
stale (ADR-090).
"""

from __future__ import annotations

GIVEN_NAMES = frozenset(
    """
aarav abhishek aditya ajay ajith akash akhil alok amit amitabh anand anil anita anjali ankit
ankita anoop anu anupam arjun arun aruna arvind ashok ashwin ayesha balaji bhaskar
bhavana bhavna biju chandra chetan darshan deepa deepak deepika dinesh divya farhan faisal
fatima ganesh gaurav gayathri geeta girish gopal gurpreet harish harpreet hemant imran irfan
jagdish jaspreet jyoti kamal karan karthik kavita kavitha kishore krishna lakshmi lokesh
madhav madhu mahesh manish manjunath manoj manpreet meena meenakshi mohammad mohammed mohan
mukesh murali murugan nagesh nandini nasreen naveen navjot neha nikhil nisha omkar padma
pankaj parth pooja pradeep prakash pramod prashant priya priyanka rahim rahul rajesh rajiv
rakesh ramesh revathi rohan rohit rupesh sachin salman sandeep sanjay santosh saranya
saravanan sarita satish selvam senthil shabana shankar shilpa shalini shweta siddharth
simran sneha sonia srinivas subramanian sudha sunil sunita suresh swati tejas uday umesh
usha varun venkat venkatesh vijay vikas vikram vinod vishal yash yogesh zainab
""".split()
)

SURNAMES = frozenset(
    """
agarwal ahmed ansari arora bajwa banerjee bhat bhatt chakraborty chatterjee chauhan
chavan chopra chowdary desai deshpande dhillon dutta gaikwad ghosh goud gowda grewal gupta
hegde hussain iyengar iyer jadhav jain joshi kamath kapoor kaur khan kulkarni kurian kurup
malhotra mathew mehta menon mirza mishra mukherjee naidu naik nair pandey panicker patel
pathan patil pawar pillai qureshi rathore reddy rizvi sandhu sarkar sawant saxena shaikh
sharma shenoy shetty shinde siddiqui sidhu singh syed thakur tiwari varghese verma yadav
""".split()
)

NAME_WORDS = GIVEN_NAMES | SURNAMES
